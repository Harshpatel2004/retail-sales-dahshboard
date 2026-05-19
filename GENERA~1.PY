"""
Synthetic retail data generator.

Produces:
  - data/raw/stores.csv
  - data/raw/products.csv
  - data/raw/customers.csv
  - data/raw/transactions.csv     (>=100,000 rows)
  - retail.db (SQLite) with the raw_transactions table populated and a dim_*
    sources table for each entity.

Design notes:
  * 22 stores across 12 regions (Canadian provinces + US states for variety).
  * 7 product lines (Electronics, Apparel, Grocery, Home, Beauty, Sports, Books).
  * Dates span two full years ending today() with weekly + seasonal cycles
    layered on top (Q4 spike, summer dip on Apparel, Grocery flat, etc.).
  * Intentionally dirty: a small fraction of rows have NULL customer_id,
    negative quantities, or duplicate transaction ids so the staging layer
    has something to clean.
"""

from __future__ import annotations

import csv
import os
import random
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
from faker import Faker

# -----------------------------------------------------------------------------
# Config
# -----------------------------------------------------------------------------
SEED = 42
N_TRANSACTIONS = 105_000  # >100k as required
N_CUSTOMERS = 8_000
N_PRODUCTS_PER_LINE = 18
DAYS_OF_HISTORY = 365 * 2

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "retail.db"

REGIONS = [
    # (region, country)
    ("Ontario", "CA"),
    ("Quebec", "CA"),
    ("British Columbia", "CA"),
    ("Alberta", "CA"),
    ("Manitoba", "CA"),
    ("Nova Scotia", "CA"),
    ("Saskatchewan", "CA"),
    ("New Brunswick", "CA"),
    ("California", "US"),
    ("New York", "US"),
    ("Texas", "US"),
    ("Washington", "US"),
]
assert len(REGIONS) == 12

# 22 stores, distributed unevenly across the 12 regions
STORE_DISTRIBUTION = [
    ("Ontario", 4),
    ("Quebec", 3),
    ("British Columbia", 2),
    ("Alberta", 2),
    ("Manitoba", 1),
    ("Nova Scotia", 1),
    ("Saskatchewan", 1),
    ("New Brunswick", 1),
    ("California", 3),
    ("New York", 2),
    ("Texas", 1),
    ("Washington", 1),
]
assert sum(c for _, c in STORE_DISTRIBUTION) == 22

STORE_TYPES = ["Flagship", "Mall", "Outlet", "Standalone"]

PRODUCT_LINES = [
    "Electronics",
    "Apparel",
    "Grocery",
    "Home",
    "Beauty",
    "Sports",
    "Books",
]

# Per-line baseline economics: (avg_price, avg_cost_ratio, base_qty)
LINE_ECONOMICS = {
    "Electronics": (220.0, 0.72, 1.2),
    "Apparel":     (55.0,  0.55, 1.6),
    "Grocery":     (12.0,  0.80, 3.4),
    "Home":        (85.0,  0.62, 1.4),
    "Beauty":      (32.0,  0.45, 1.8),
    "Sports":      (75.0,  0.60, 1.3),
    "Books":       (18.0,  0.50, 1.5),
}

PAYMENT_METHODS = ["Credit", "Debit", "Cash", "Mobile", "Gift Card"]
PAYMENT_WEIGHTS = [0.42, 0.28, 0.12, 0.13, 0.05]


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------
def seasonality_multiplier(d: date, product_line: str) -> float:
    """Combine annual seasonality, weekly cycle, and small noise."""
    # Annual: Q4 spike for everything, summer boost for Sports/Apparel,
    # back-to-school for Books in August.
    month = d.month
    annual = 1.0
    if month in (11, 12):
        annual *= 1.35
    elif month in (6, 7, 8) and product_line in ("Sports", "Apparel"):
        annual *= 1.20
    elif month == 8 and product_line == "Books":
        annual *= 1.30
    elif month in (1, 2):  # post-holiday dip
        annual *= 0.85

    # Weekly cycle (busier on Fri/Sat/Sun)
    weekday = d.weekday()  # 0=Mon
    weekly = {0: 0.85, 1: 0.85, 2: 0.95, 3: 1.0, 4: 1.15, 5: 1.30, 6: 1.20}[weekday]

    # Small noise
    noise = np.random.normal(1.0, 0.08)

    return float(max(0.2, annual * weekly * noise))


def write_csv(path: Path, header: list[str], rows) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)
            n += 1
    return n


# -----------------------------------------------------------------------------
# Generators
# -----------------------------------------------------------------------------
def generate_stores(fake: Faker) -> list[dict]:
    stores = []
    store_id = 1
    today = date.today()
    for region, count in STORE_DISTRIBUTION:
        for _ in range(count):
            opening = today - timedelta(days=random.randint(365, 365 * 10))
            stores.append({
                "store_id": store_id,
                "store_name": f"{region} {fake.street_name()} Store",
                "region": region,
                "country": dict(REGIONS)[region],
                "store_type": random.choice(STORE_TYPES),
                "opening_date": opening.isoformat(),
            })
            store_id += 1
    return stores


def generate_products() -> list[dict]:
    products = []
    pid = 1
    for line in PRODUCT_LINES:
        avg_price, cost_ratio, _ = LINE_ECONOMICS[line]
        for i in range(N_PRODUCTS_PER_LINE):
            price = round(max(2.0, np.random.normal(avg_price, avg_price * 0.25)), 2)
            cost = round(price * np.random.normal(cost_ratio, 0.05), 2)
            cost = max(0.5, min(cost, price * 0.95))
            products.append({
                "product_id": pid,
                "product_name": f"{line} Item {i+1:03d}",
                "product_line": line,
                "unit_price": price,
                "unit_cost": round(cost, 2),
            })
            pid += 1
    return products


def generate_customers(fake: Faker) -> list[dict]:
    customers = []
    tiers = ["Bronze", "Silver", "Gold", "Platinum"]
    tier_weights = [0.55, 0.27, 0.13, 0.05]
    today = date.today()
    for cid in range(1, N_CUSTOMERS + 1):
        signup = today - timedelta(days=random.randint(1, 365 * 5))
        customers.append({
            "customer_id": cid,
            "customer_name": fake.name(),
            "email": fake.unique.email(),
            "signup_date": signup.isoformat(),
            "loyalty_tier": random.choices(tiers, weights=tier_weights, k=1)[0],
        })
    return customers


def generate_transactions(stores, products, customers):
    """Yield transaction dicts. Generates slightly more than N_TRANSACTIONS so
    that after dedupe/cleaning we are still safely over 100k."""
    today = date.today()
    start = today - timedelta(days=DAYS_OF_HISTORY)

    store_ids = [s["store_id"] for s in stores]
    # Pre-bucket products by line for faster sampling
    products_by_line = {}
    for p in products:
        products_by_line.setdefault(p["product_line"], []).append(p)
    line_names = list(products_by_line.keys())
    customer_ids = [c["customer_id"] for c in customers]

    txn_id = 1
    emitted = 0
    # Slight oversample to leave room for ~2% intentional dirt
    target = int(N_TRANSACTIONS * 1.03)

    while emitted < target:
        # Random date with seasonality bias: more rows on busy days.
        offset = random.randint(0, DAYS_OF_HISTORY)
        d = start + timedelta(days=offset)

        product_line = random.choice(line_names)
        product = random.choice(products_by_line[product_line])
        store_id = random.choice(store_ids)
        # 8% of transactions are anonymous (no customer)
        customer_id = random.choice(customer_ids) if random.random() > 0.08 else None

        mult = seasonality_multiplier(d, product_line)
        base_qty = LINE_ECONOMICS[product_line][2]
        qty = max(1, int(np.random.poisson(base_qty * mult)))

        # Discount distribution: most rows 0, some 5/10/15/20%, occasional 30%.
        discount = float(np.random.choice(
            [0.0, 0.05, 0.10, 0.15, 0.20, 0.30],
            p=[0.55, 0.18, 0.13, 0.08, 0.04, 0.02],
        ))

        # Slight price variation per transaction (sales / markdowns)
        unit_price = round(product["unit_price"] * np.random.normal(1.0, 0.04), 2)
        unit_cost = product["unit_cost"]

        payment = random.choices(PAYMENT_METHODS, weights=PAYMENT_WEIGHTS, k=1)[0]

        # Inject a little dirt:
        # - 0.5% have negative quantities (refund recorded incorrectly)
        # - 0.3% have NULL unit_price
        # - 1.0% will be duplicated downstream
        if random.random() < 0.005:
            qty = -qty
        if random.random() < 0.003:
            unit_price = None

        row = {
            "transaction_id": txn_id,
            "store_id": store_id,
            "product_id": product["product_id"],
            "customer_id": customer_id,
            "transaction_date": d.isoformat(),
            "quantity": qty,
            "unit_price": unit_price,
            "unit_cost": unit_cost,
            "discount": discount,
            "payment_method": payment,
        }
        yield row
        txn_id += 1
        emitted += 1

        # 1% duplicates
        if random.random() < 0.01:
            yield row
            emitted += 1


# -----------------------------------------------------------------------------
# Writers
# -----------------------------------------------------------------------------
def write_db(stores, products, customers, txn_rows_path: Path) -> int:
    """Load CSVs into SQLite. Returns the raw_transactions row count."""
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # Create source tables (these are the *raw* loads; the ETL re-creates the
    # canonical dim_* tables in 01_schema.sql).
    cur.executescript("""
        DROP TABLE IF EXISTS raw_transactions;
        CREATE TABLE raw_transactions (
            transaction_id   INTEGER,
            store_id         INTEGER,
            product_id       INTEGER,
            customer_id      INTEGER,
            transaction_date TEXT,
            quantity         INTEGER,
            unit_price       REAL,
            unit_cost        REAL,
            discount         REAL,
            payment_method   TEXT
        );

        DROP TABLE IF EXISTS src_stores;
        CREATE TABLE src_stores (
            store_id     INTEGER PRIMARY KEY,
            store_name   TEXT,
            region       TEXT,
            country      TEXT,
            store_type   TEXT,
            opening_date TEXT
        );

        DROP TABLE IF EXISTS src_products;
        CREATE TABLE src_products (
            product_id   INTEGER PRIMARY KEY,
            product_name TEXT,
            product_line TEXT,
            unit_price   REAL,
            unit_cost    REAL
        );

        DROP TABLE IF EXISTS src_customers;
        CREATE TABLE src_customers (
            customer_id  INTEGER PRIMARY KEY,
            customer_name TEXT,
            email        TEXT,
            signup_date  TEXT,
            loyalty_tier TEXT
        );
    """)

    cur.executemany(
        "INSERT INTO src_stores VALUES (?,?,?,?,?,?)",
        [(s["store_id"], s["store_name"], s["region"], s["country"],
          s["store_type"], s["opening_date"]) for s in stores],
    )
    cur.executemany(
        "INSERT INTO src_products VALUES (?,?,?,?,?)",
        [(p["product_id"], p["product_name"], p["product_line"],
          p["unit_price"], p["unit_cost"]) for p in products],
    )
    cur.executemany(
        "INSERT INTO src_customers VALUES (?,?,?,?,?)",
        [(c["customer_id"], c["customer_name"], c["email"],
          c["signup_date"], c["loyalty_tier"]) for c in customers],
    )

    # Stream transactions from CSV into the DB in batches.
    n = 0
    batch = []
    BATCH_SIZE = 5_000
    with txn_rows_path.open("r", encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader)  # header
        for row in reader:
            # CSV stores empty strings for NULLs; coerce.
            tid, sid, pid, cid, d, q, up, uc, disc, pm = row
            batch.append((
                int(tid),
                int(sid),
                int(pid),
                int(cid) if cid != "" else None,
                d,
                int(q),
                float(up) if up != "" else None,
                float(uc),
                float(disc),
                pm,
            ))
            if len(batch) >= BATCH_SIZE:
                cur.executemany(
                    "INSERT INTO raw_transactions VALUES (?,?,?,?,?,?,?,?,?,?)",
                    batch,
                )
                n += len(batch)
                batch = []
        if batch:
            cur.executemany(
                "INSERT INTO raw_transactions VALUES (?,?,?,?,?,?,?,?,?,?)",
                batch,
            )
            n += len(batch)

    conn.commit()
    conn.close()
    return n


def main():
    random.seed(SEED)
    np.random.seed(SEED)
    fake = Faker()
    Faker.seed(SEED)

    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/4] Generating stores ...")
    stores = generate_stores(fake)
    write_csv(
        RAW_DIR / "stores.csv",
        ["store_id", "store_name", "region", "country", "store_type", "opening_date"],
        ([s["store_id"], s["store_name"], s["region"], s["country"],
          s["store_type"], s["opening_date"]] for s in stores),
    )
    print(f"      -> {len(stores)} stores across {len(set(s['region'] for s in stores))} regions")

    print("[2/4] Generating products ...")
    products = generate_products()
    write_csv(
        RAW_DIR / "products.csv",
        ["product_id", "product_name", "product_line", "unit_price", "unit_cost"],
        ([p["product_id"], p["product_name"], p["product_line"],
          p["unit_price"], p["unit_cost"]] for p in products),
    )
    print(f"      -> {len(products)} products across {len(PRODUCT_LINES)} lines")

    print("[3/4] Generating customers ...")
    customers = generate_customers(fake)
    write_csv(
        RAW_DIR / "customers.csv",
        ["customer_id", "customer_name", "email", "signup_date", "loyalty_tier"],
        ([c["customer_id"], c["customer_name"], c["email"],
          c["signup_date"], c["loyalty_tier"]] for c in customers),
    )
    print(f"      -> {len(customers)} customers")

    print(f"[4/4] Generating ~{N_TRANSACTIONS:,} transactions (this can take a minute) ...")
    txn_csv = RAW_DIR / "transactions.csv"
    txn_count = write_csv(
        txn_csv,
        ["transaction_id", "store_id", "product_id", "customer_id",
         "transaction_date", "quantity", "unit_price", "unit_cost",
         "discount", "payment_method"],
        (
            [r["transaction_id"], r["store_id"], r["product_id"],
             r["customer_id"] if r["customer_id"] is not None else "",
             r["transaction_date"], r["quantity"],
             r["unit_price"] if r["unit_price"] is not None else "",
             r["unit_cost"], r["discount"], r["payment_method"]]
            for r in generate_transactions(stores, products, customers)
        ),
    )
    print(f"      -> wrote {txn_count:,} transaction rows to {txn_csv}")

    print("[load] Loading into SQLite -> retail.db ...")
    loaded = write_db(stores, products, customers, txn_csv)
    print(f"      -> {loaded:,} rows in raw_transactions")
    print(f"\nDone. Database at: {DB_PATH}")
    print("Next step: python -m pipeline.etl")


if __name__ == "__main__":
    main()
