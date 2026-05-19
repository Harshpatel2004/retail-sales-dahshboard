-- =============================================================================
-- 03_marts.sql
-- Builds the fact table (fct_sales), populates dim_dates via a recursive CTE,
-- and exposes the analytical marts used by the dashboard and KPIs.
--
-- Window functions used:
--   * LAG()      - month-over-month and year-over-year growth
--   * RANK()     - store leaderboard
--   * NTILE(4)   - performance cohorts
--   * AVG() OVER (... ROWS BETWEEN ...) - rolling moving averages
-- SQLite-compatible.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Populate dim_dates with a recursive CTE.
-- Range: min/max date observed in the staged transactions.
-- -----------------------------------------------------------------------------
DELETE FROM dim_dates;

WITH RECURSIVE bounds(min_d, max_d) AS (
    SELECT MIN(transaction_date), MAX(transaction_date) FROM stg_transactions
),
calendar(d) AS (
    SELECT min_d FROM bounds
    UNION ALL
    SELECT DATE(d, '+1 day')
    FROM calendar, bounds
    WHERE d < bounds.max_d
)
INSERT INTO dim_dates (
    date_key, year, quarter, month, month_name, week,
    day_of_month, day_of_week, is_weekend
)
SELECT
    d                                                        AS date_key,
    CAST(strftime('%Y', d) AS INTEGER)                       AS year,
    ((CAST(strftime('%m', d) AS INTEGER) - 1) / 3) + 1       AS quarter,
    CAST(strftime('%m', d) AS INTEGER)                       AS month,
    CASE CAST(strftime('%m', d) AS INTEGER)
        WHEN 1 THEN 'January' WHEN 2 THEN 'February' WHEN 3  THEN 'March'
        WHEN 4 THEN 'April'   WHEN 5 THEN 'May'      WHEN 6  THEN 'June'
        WHEN 7 THEN 'July'    WHEN 8 THEN 'August'   WHEN 9  THEN 'September'
        WHEN 10 THEN 'October' WHEN 11 THEN 'November' WHEN 12 THEN 'December'
    END                                                      AS month_name,
    CAST(strftime('%W', d) AS INTEGER)                       AS week,
    CAST(strftime('%d', d) AS INTEGER)                       AS day_of_month,
    CAST(strftime('%w', d) AS INTEGER)                       AS day_of_week,
    CASE WHEN CAST(strftime('%w', d) AS INTEGER) IN (0, 6) THEN 1 ELSE 0 END AS is_weekend
FROM calendar;


-- -----------------------------------------------------------------------------
-- FACT: fct_sales
-- Materialized as a TABLE (not a view) because every mart joins it - far faster.
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS fct_sales;

CREATE TABLE fct_sales AS
SELECT
    s.transaction_id,
    s.store_id,
    s.product_id,
    s.customer_id,
    s.transaction_date,
    s.quantity,
    s.unit_price,
    s.unit_cost,
    s.discount,
    s.payment_method,
    -- Derived measures
    ROUND(s.quantity * s.unit_price * (1.0 - s.discount), 4)             AS revenue,
    ROUND(s.quantity * s.unit_cost,                          4)          AS cost,
    ROUND(s.quantity * s.unit_price * (1.0 - s.discount)
        - s.quantity * s.unit_cost,                          4)          AS profit,
    -- Foreign-key style helpers
    p.product_line,
    st.region,
    st.country,
    st.store_type
FROM stg_transactions s
JOIN dim_products  p  ON p.product_id  = s.product_id
JOIN dim_stores    st ON st.store_id   = s.store_id;

CREATE INDEX idx_fct_sales_date    ON fct_sales(transaction_date);
CREATE INDEX idx_fct_sales_line    ON fct_sales(product_line);
CREATE INDEX idx_fct_sales_region  ON fct_sales(region);
CREATE INDEX idx_fct_sales_store   ON fct_sales(store_id);


-- -----------------------------------------------------------------------------
-- MART: profit by product line  (with MoM growth via LAG)
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS mart_kpi_profit_by_product_line;
CREATE VIEW mart_kpi_profit_by_product_line AS
WITH monthly AS (
    SELECT
        product_line,
        strftime('%Y-%m', transaction_date) AS year_month,
        SUM(revenue) AS revenue,
        SUM(cost)    AS cost,
        SUM(profit)  AS profit
    FROM fct_sales
    GROUP BY product_line, year_month
)
SELECT
    product_line,
    year_month,
    ROUND(revenue, 2)                                       AS revenue,
    ROUND(cost,    2)                                       AS cost,
    ROUND(profit,  2)                                       AS profit,
    ROUND(CASE WHEN revenue > 0 THEN profit / revenue * 100.0 ELSE 0 END, 2)
                                                            AS profit_margin_pct,
    ROUND(
        revenue - LAG(revenue) OVER (PARTITION BY product_line ORDER BY year_month),
        2
    )                                                       AS revenue_delta_mom,
    ROUND(
        CASE
            WHEN LAG(revenue) OVER (PARTITION BY product_line ORDER BY year_month) > 0
            THEN (revenue - LAG(revenue) OVER (PARTITION BY product_line ORDER BY year_month))
                 / LAG(revenue) OVER (PARTITION BY product_line ORDER BY year_month) * 100.0
            ELSE NULL
        END, 2
    )                                                       AS revenue_growth_mom_pct
FROM monthly;


-- -----------------------------------------------------------------------------
-- MART: regional efficiency
-- Revenue per store per region + DENSE_RANK ordering.
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS mart_regional_efficiency;
CREATE VIEW mart_regional_efficiency AS
WITH region_agg AS (
    SELECT
        region,
        country,
        COUNT(DISTINCT store_id) AS n_stores,
        SUM(revenue)             AS total_revenue,
        SUM(profit)              AS total_profit,
        SUM(quantity)            AS total_units
    FROM fct_sales
    GROUP BY region, country
)
SELECT
    region,
    country,
    n_stores,
    ROUND(total_revenue, 2)                                AS total_revenue,
    ROUND(total_profit,  2)                                AS total_profit,
    total_units,
    ROUND(total_revenue / n_stores, 2)                     AS revenue_per_store,
    ROUND(total_profit  / n_stores, 2)                     AS profit_per_store,
    DENSE_RANK() OVER (ORDER BY total_revenue / n_stores DESC) AS efficiency_rank
FROM region_agg;


-- -----------------------------------------------------------------------------
-- MART: seasonal demand
-- Weekly unit volume by product line, with a 4-week moving average and the
-- prior-year same-week value for YoY comparison.
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS mart_seasonal_demand;
CREATE VIEW mart_seasonal_demand AS
WITH weekly AS (
    SELECT
        product_line,
        strftime('%Y', transaction_date)                   AS year,
        CAST(strftime('%W', transaction_date) AS INTEGER)  AS week_of_year,
        -- week_start: first day of the ISO week (Monday). SQLite weekday('%w') 0=Sun.
        DATE(transaction_date,
             'weekday 0', '-6 days')                       AS week_start,
        SUM(quantity)                                      AS units,
        SUM(revenue)                                       AS revenue
    FROM fct_sales
    GROUP BY product_line, year, week_of_year, week_start
)
SELECT
    product_line,
    year,
    week_of_year,
    week_start,
    units,
    ROUND(revenue, 2) AS revenue,
    ROUND(
        AVG(units) OVER (
            PARTITION BY product_line
            ORDER BY week_start
            ROWS BETWEEN 3 PRECEDING AND CURRENT ROW
        ), 2
    )                                                       AS units_ma_4w,
    LAG(units, 52) OVER (
        PARTITION BY product_line
        ORDER BY week_start
    )                                                       AS units_prior_year,
    ROUND(
        CASE
            WHEN LAG(units, 52) OVER (PARTITION BY product_line ORDER BY week_start) > 0
            THEN (units - LAG(units, 52) OVER (PARTITION BY product_line ORDER BY week_start))
                 * 100.0 / LAG(units, 52) OVER (PARTITION BY product_line ORDER BY week_start)
            ELSE NULL
        END, 2
    )                                                       AS yoy_growth_pct
FROM weekly;


-- -----------------------------------------------------------------------------
-- MART: store performance
-- RANK by revenue + NTILE(4) cohorting.
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS mart_store_performance;
CREATE VIEW mart_store_performance AS
WITH store_agg AS (
    SELECT
        f.store_id,
        s.store_name,
        s.region,
        s.store_type,
        COUNT(*)            AS n_transactions,
        SUM(f.revenue)      AS total_revenue,
        SUM(f.profit)       AS total_profit,
        AVG(f.revenue)      AS avg_basket_revenue
    FROM fct_sales f
    JOIN dim_stores s ON s.store_id = f.store_id
    GROUP BY f.store_id, s.store_name, s.region, s.store_type
)
SELECT
    store_id,
    store_name,
    region,
    store_type,
    n_transactions,
    ROUND(total_revenue, 2)                                       AS total_revenue,
    ROUND(total_profit,  2)                                       AS total_profit,
    ROUND(avg_basket_revenue, 2)                                  AS avg_basket_revenue,
    ROUND(
        CASE WHEN total_revenue > 0
             THEN total_profit / total_revenue * 100.0
             ELSE 0 END,
        2
    )                                                              AS profit_margin_pct,
    RANK()       OVER (ORDER BY total_revenue DESC)                AS revenue_rank,
    DENSE_RANK() OVER (PARTITION BY region ORDER BY total_revenue DESC) AS region_rank,
    NTILE(4)     OVER (ORDER BY total_revenue DESC)                AS performance_quartile
FROM store_agg;
