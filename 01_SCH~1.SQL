-- =============================================================================
-- 01_schema.sql
-- Canonical schema for the retail data warehouse.
--   * raw_transactions is created and loaded by data/generate_data.py.
--   * This file defines the dimension tables and their relationships,
--     then populates them from the src_* tables also loaded by the generator.
--   * Indexes are created to make the analytical marts in 03_marts.sql fast.
-- SQLite-compatible.
-- =============================================================================

PRAGMA foreign_keys = ON;

-- -----------------------------------------------------------------------------
-- DIM: stores
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS dim_stores;
CREATE TABLE dim_stores (
    store_id      INTEGER PRIMARY KEY,
    store_name    TEXT    NOT NULL,
    region        TEXT    NOT NULL,
    country       TEXT    NOT NULL,
    store_type    TEXT    NOT NULL CHECK (store_type IN ('Flagship','Mall','Outlet','Standalone')),
    opening_date  TEXT    NOT NULL
);
CREATE INDEX idx_dim_stores_region ON dim_stores(region);

INSERT INTO dim_stores (store_id, store_name, region, country, store_type, opening_date)
SELECT store_id, store_name, region, country, store_type, opening_date
FROM src_stores;


-- -----------------------------------------------------------------------------
-- DIM: products
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS dim_products;
CREATE TABLE dim_products (
    product_id    INTEGER PRIMARY KEY,
    product_name  TEXT    NOT NULL,
    product_line  TEXT    NOT NULL,
    unit_price    REAL    NOT NULL CHECK (unit_price > 0),
    unit_cost     REAL    NOT NULL CHECK (unit_cost > 0)
);
CREATE INDEX idx_dim_products_line ON dim_products(product_line);

INSERT INTO dim_products (product_id, product_name, product_line, unit_price, unit_cost)
SELECT product_id, product_name, product_line, unit_price, unit_cost
FROM src_products;


-- -----------------------------------------------------------------------------
-- DIM: customers
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS dim_customers;
CREATE TABLE dim_customers (
    customer_id    INTEGER PRIMARY KEY,
    customer_name  TEXT    NOT NULL,
    email          TEXT    NOT NULL,
    signup_date    TEXT    NOT NULL,
    loyalty_tier   TEXT    NOT NULL CHECK (loyalty_tier IN ('Bronze','Silver','Gold','Platinum'))
);
CREATE INDEX idx_dim_customers_tier ON dim_customers(loyalty_tier);

INSERT INTO dim_customers (customer_id, customer_name, email, signup_date, loyalty_tier)
SELECT customer_id, customer_name, email, signup_date, loyalty_tier
FROM src_customers;


-- -----------------------------------------------------------------------------
-- DIM: dates (built via recursive CTE in 03_marts.sql)
-- We define the table here so FKs / indexes resolve cleanly.
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS dim_dates;
CREATE TABLE dim_dates (
    date_key     TEXT PRIMARY KEY,    -- YYYY-MM-DD
    year         INTEGER NOT NULL,
    quarter      INTEGER NOT NULL,
    month        INTEGER NOT NULL,
    month_name   TEXT    NOT NULL,
    week         INTEGER NOT NULL,
    day_of_month INTEGER NOT NULL,
    day_of_week  INTEGER NOT NULL,    -- 0=Sun, 6=Sat (SQLite strftime '%w')
    is_weekend   INTEGER NOT NULL
);
CREATE INDEX idx_dim_dates_year_month ON dim_dates(year, month);


-- -----------------------------------------------------------------------------
-- Indexes on raw_transactions to speed up downstream joins.
-- -----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_raw_txn_store    ON raw_transactions(store_id);
CREATE INDEX IF NOT EXISTS idx_raw_txn_product  ON raw_transactions(product_id);
CREATE INDEX IF NOT EXISTS idx_raw_txn_customer ON raw_transactions(customer_id);
CREATE INDEX IF NOT EXISTS idx_raw_txn_date     ON raw_transactions(transaction_date);
