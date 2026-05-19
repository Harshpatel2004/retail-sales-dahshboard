"""
Data quality runner.

Executes sql/05_quality_checks.sql against retail.db. Each row of the result
set is `(check_name, status, detail)`. Any row where status != 'PASS' raises.
"""

from __future__ import annotations

import logging
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "retail.db"
SQL_DIR = ROOT / "sql"
QUALITY_FILE = "05_quality_checks.sql"


class QualityCheckFailed(RuntimeError):
    """Raised when one or more quality assertions fail."""


def run_quality_checks(
    db_path: Path = DB_PATH,
    sql_dir: Path = SQL_DIR,
    logger: logging.Logger | None = None,
) -> list[tuple[str, str, str]]:
    log = logger or logging.getLogger("retail.quality")
    sql_path = Path(sql_dir) / QUALITY_FILE
    if not sql_path.exists():
        raise FileNotFoundError(sql_path)

    sql = sql_path.read_text(encoding="utf-8")
    log.info("[quality] running %d-byte checks file", len(sql))

    with sqlite3.connect(db_path) as conn:
        rows = list(conn.execute(sql))

    failures = []
    for check_name, status, detail in rows:
        prefix = "OK  " if status == "PASS" else "FAIL"
        log.info("[quality] %s  %-35s  %s", prefix, check_name, detail)
        if status != "PASS":
            failures.append((check_name, status, detail))

    if failures:
        msg = "Quality checks failed: " + ", ".join(f[0] for f in failures)
        raise QualityCheckFailed(msg)
    log.info("[quality] all %d checks passed", len(rows))
    return rows


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        run_quality_checks()
    except QualityCheckFailed as exc:
        logging.error(str(exc))
        return 1
    except Exception as exc:
        logging.exception("Quality runner crashed: %s", exc)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
