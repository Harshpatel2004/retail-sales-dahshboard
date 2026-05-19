"""
RetailETL orchestrator.

Reads each SQL file under sql/ in order, executes it against retail.db, and
finishes with the data-quality assertions in 05_quality_checks.sql.

Usage:
    python -m pipeline.etl
"""

from __future__ import annotations

import logging
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "sql"
DB_PATH = ROOT / "retail.db"

# Order matters: schema -> staging -> marts -> kpis. Quality runs separately.
PIPELINE_FILES = [
    "01_schema.sql",
    "02_staging.sql",
    "03_marts.sql",
    "04_kpis.sql",
]


def _configure_logging() -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    return logging.getLogger("retail.etl")


class RetailETL:
    """Run the SQL-first ETL pipeline."""

    def __init__(self, db_path: Path = DB_PATH, sql_dir: Path = SQL_DIR):
        self.db_path = Path(db_path)
        self.sql_dir = Path(sql_dir)
        self.log = _configure_logging()

    # ---------- public API ---------- #
    def run_all(self) -> None:
        """End-to-end: extract -> transform -> load -> quality."""
        self.log.info("Pipeline start. DB=%s", self.db_path)
        self.extract()
        self.transform()
        self.load()
        self.quality()
        self.log.info("Pipeline complete.")

    def extract(self) -> None:
        """Verify the raw source tables exist (data/generate_data.py loads them)."""
        self.log.info("[extract] verifying raw_transactions ...")
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"{self.db_path} not found. Run `python data/generate_data.py` first."
            )
        with sqlite3.connect(self.db_path) as conn:
            for tbl in ("raw_transactions", "src_stores", "src_products", "src_customers"):
                row = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                    (tbl,),
                ).fetchone()
                if not row:
                    raise RuntimeError(
                        f"Source table `{tbl}` missing. "
                        f"Run `python data/generate_data.py` to (re)generate."
                    )
            n_raw = conn.execute("SELECT COUNT(*) FROM raw_transactions").fetchone()[0]
            self.log.info("[extract] raw_transactions has %s rows", f"{n_raw:,}")

    def transform(self) -> None:
        """Apply schema + staging + marts SQL scripts."""
        self._exec_sql_file("01_schema.sql", phase="schema")
        self._exec_sql_file("02_staging.sql", phase="staging")
        self._exec_sql_file("03_marts.sql", phase="marts")

    def load(self) -> None:
        """Build the final KPI views (consumed by dashboard)."""
        self._exec_sql_file("04_kpis.sql", phase="kpis")

    def quality(self) -> None:
        """Run quality assertions. Raises if anything is FAIL."""
        from .quality import run_quality_checks
        run_quality_checks(self.db_path, self.sql_dir, logger=self.log)

    # ---------- internals ---------- #
    def _exec_sql_file(self, filename: str, phase: str) -> None:
        path = self.sql_dir / filename
        if not path.exists():
            raise FileNotFoundError(path)
        sql = path.read_text(encoding="utf-8")
        self.log.info("[%s] executing %s (%d chars)", phase, filename, len(sql))
        with sqlite3.connect(self.db_path) as conn:
            # executescript handles multi-statement SQL files.
            conn.executescript(sql)
            conn.commit()
        self.log.info("[%s] %s done", phase, filename)


def main() -> int:
    try:
        RetailETL().run_all()
    except Exception as exc:
        logging.error("Pipeline failed: %s", exc, exc_info=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
