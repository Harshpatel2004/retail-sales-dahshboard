-- =============================================================================
-- 05_quality_checks.sql
-- Each query returns a single row with: check_name, status, detail.
-- status is 'PASS' or 'FAIL'. pipeline/quality.py concatenates them via
-- UNION ALL and raises if anything is FAIL.
-- =============================================================================

-- Check 1: fct_sales must hold at least 95,000 rows (we generate ~105k, some
-- rows are filtered out by staging; 95k is a comfortable floor).
SELECT
    'row_count_fct_sales_min_95k' AS check_name,
    CASE WHEN (SELECT COUNT(*) FROM fct_sales) >= 95000 THEN 'PASS' ELSE 'FAIL' END AS status,
    'rows=' || (SELECT COUNT(*) FROM fct_sales) AS detail

UNION ALL

-- Check 2: no NULLs in critical fct_sales columns
SELECT
    'fct_sales_no_critical_nulls',
    CASE WHEN (
        SELECT COUNT(*) FROM fct_sales
        WHERE store_id IS NULL OR product_id IS NULL
           OR transaction_date IS NULL OR quantity IS NULL
           OR unit_price IS NULL OR unit_cost IS NULL
    ) = 0 THEN 'PASS' ELSE 'FAIL' END,
    'nulls=' || (
        SELECT COUNT(*) FROM fct_sales
        WHERE store_id IS NULL OR product_id IS NULL
           OR transaction_date IS NULL OR quantity IS NULL
           OR unit_price IS NULL OR unit_cost IS NULL
    )

UNION ALL

-- Check 3: revenue reconciliation
-- Sum of (qty * price * (1-discount)) in stg_transactions must equal sum(revenue)
-- in fct_sales to within 1 cent per row (rounding tolerance).
SELECT
    'revenue_reconciles_stg_to_fct',
    CASE WHEN
        ABS(
            (SELECT COALESCE(SUM(quantity * unit_price * (1.0 - discount)), 0) FROM stg_transactions)
          - (SELECT COALESCE(SUM(revenue), 0) FROM fct_sales)
        ) < 1.0
        THEN 'PASS' ELSE 'FAIL' END,
    'delta=' || ROUND(
        ABS(
            (SELECT COALESCE(SUM(quantity * unit_price * (1.0 - discount)), 0) FROM stg_transactions)
          - (SELECT COALESCE(SUM(revenue), 0) FROM fct_sales)
        ), 4)

UNION ALL

-- Check 4: every store has at least one sale
SELECT
    'every_store_has_sales',
    CASE WHEN (
        SELECT COUNT(*) FROM dim_stores
        WHERE store_id NOT IN (SELECT DISTINCT store_id FROM fct_sales)
    ) = 0 THEN 'PASS' ELSE 'FAIL' END,
    'silent_stores=' || (
        SELECT COUNT(*) FROM dim_stores
        WHERE store_id NOT IN (SELECT DISTINCT store_id FROM fct_sales)
    )

UNION ALL

-- Check 5: 22 stores, 12 regions
SELECT
    'expected_22_stores_12_regions',
    CASE WHEN
        (SELECT COUNT(*) FROM dim_stores) = 22
        AND (SELECT COUNT(DISTINCT region) FROM dim_stores) = 12
        THEN 'PASS' ELSE 'FAIL' END,
    'stores=' || (SELECT COUNT(*) FROM dim_stores) ||
        ', regions=' || (SELECT COUNT(DISTINCT region) FROM dim_stores)

UNION ALL

-- Check 6: dim_dates is dense (no gaps) -- count must equal datediff + 1
SELECT
    'dim_dates_is_dense',
    CASE WHEN (SELECT COUNT(*) FROM dim_dates) =
              (
                SELECT CAST(JULIANDAY(MAX(date_key)) - JULIANDAY(MIN(date_key)) AS INTEGER) + 1
                FROM dim_dates
              )
         THEN 'PASS' ELSE 'FAIL' END,
    'rows=' || (SELECT COUNT(*) FROM dim_dates)

UNION ALL

-- Check 7: no negative profit margins above an impossible threshold
-- (sanity: if any line's overall margin is < -50% the data is broken)
SELECT
    'no_absurd_negative_margins',
    CASE WHEN (
        SELECT COUNT(*) FROM kpi_profit_margin_by_line
        WHERE profit_margin_pct < -50
    ) = 0 THEN 'PASS' ELSE 'FAIL' END,
    'offending_lines=' || (
        SELECT COUNT(*) FROM kpi_profit_margin_by_line
        WHERE profit_margin_pct < -50
    )

UNION ALL

-- Check 8: discount values within [0,1]
SELECT
    'discount_in_valid_range',
    CASE WHEN (
        SELECT COUNT(*) FROM fct_sales
        WHERE discount < 0 OR discount > 1
    ) = 0 THEN 'PASS' ELSE 'FAIL' END,
    'bad_rows=' || (
        SELECT COUNT(*) FROM fct_sales WHERE discount < 0 OR discount > 1
    );
