-- =============================================================================
-- 02_staging.sql
-- Cleans raw_transactions and exposes a single trusted view: stg_transactions.
-- Handled here:
--   * duplicates on transaction_id           -> ROW_NUMBER() keep first
--   * NULL unit_price                        -> coalesce from dim_products
--   * NULL customer_id                       -> kept (anonymous purchases ok)
--   * negative quantity                      -> ABS() (refund miskey -> positive sale)
--   * unit_price <= 0                        -> filtered out
--   * transaction_date NULL/empty            -> filtered out
--   * type casting of dates / numerics       -> explicit CAST in select
-- =============================================================================

DROP VIEW IF EXISTS stg_transactions;

CREATE VIEW stg_transactions AS
WITH deduped AS (
    SELECT
        rt.transaction_id,
        rt.store_id,
        rt.product_id,
        rt.customer_id,
        rt.transaction_date,
        rt.quantity,
        rt.unit_price,
        rt.unit_cost,
        rt.discount,
        rt.payment_method,
        ROW_NUMBER() OVER (
            PARTITION BY rt.transaction_id
            ORDER BY rt.transaction_date
        ) AS rn
    FROM raw_transactions rt
),
cleaned AS (
    SELECT
        d.transaction_id,
        d.store_id,
        d.product_id,
        d.customer_id,
        DATE(d.transaction_date)                                       AS transaction_date,
        ABS(CAST(d.quantity AS INTEGER))                               AS quantity,
        COALESCE(d.unit_price, p.unit_price)                           AS unit_price,
        COALESCE(d.unit_cost,  p.unit_cost)                            AS unit_cost,
        COALESCE(d.discount, 0.0)                                     AS discount,
        COALESCE(NULLIF(TRIM(d.payment_method), ''), 'Unknown')        AS payment_method
    FROM deduped d
    LEFT JOIN dim_products p ON p.product_id = d.product_id
    WHERE d.rn = 1                                  -- drop duplicate rows
      AND d.transaction_date IS NOT NULL
      AND TRIM(d.transaction_date) <> ''
      AND d.store_id IS NOT NULL
      AND d.product_id IS NOT NULL
)
SELECT
    transaction_id,
    store_id,
    product_id,
    customer_id,
    transaction_date,
    quantity,
    unit_price,
    unit_cost,
    discount,
    payment_method
FROM cleaned
WHERE quantity > 0
  AND unit_price > 0
  AND unit_cost  > 0
  AND discount BETWEEN 0 AND 1;
