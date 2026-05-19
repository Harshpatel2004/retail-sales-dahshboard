-- =============================================================================
-- 04_kpis.sql
-- Final KPI views consumed by the dashboard and the notebook. These are the
-- "answers" surfaced to the business -- everything below is a thin wrapper
-- around the marts in 03_marts.sql.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Headline numbers (single row)
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS kpi_overview;
CREATE VIEW kpi_overview AS
SELECT
    COUNT(*)                                          AS total_transactions,
    COUNT(DISTINCT store_id)                          AS active_stores,
    COUNT(DISTINCT region)                            AS active_regions,
    COUNT(DISTINCT product_id)                        AS active_products,
    COUNT(DISTINCT customer_id)                       AS unique_customers,
    ROUND(SUM(revenue), 2)                            AS total_revenue,
    ROUND(SUM(cost),    2)                            AS total_cost,
    ROUND(SUM(profit),  2)                            AS total_profit,
    ROUND(SUM(profit) * 100.0 / NULLIF(SUM(revenue), 0), 2)
                                                       AS profit_margin_pct,
    ROUND(AVG(revenue), 2)                            AS avg_basket_revenue,
    MIN(transaction_date)                             AS first_txn_date,
    MAX(transaction_date)                             AS last_txn_date
FROM fct_sales;


-- -----------------------------------------------------------------------------
-- Profit margin by product line (rolled up over full history)
-- Resume KPI #1
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS kpi_profit_margin_by_line;
CREATE VIEW kpi_profit_margin_by_line AS
SELECT
    product_line,
    ROUND(SUM(revenue), 2)                                          AS revenue,
    ROUND(SUM(cost),    2)                                          AS cost,
    ROUND(SUM(profit),  2)                                          AS profit,
    ROUND(SUM(profit) * 100.0 / NULLIF(SUM(revenue), 0), 2)         AS profit_margin_pct,
    SUM(quantity)                                                   AS total_units,
    RANK() OVER (ORDER BY SUM(profit) * 100.0 / NULLIF(SUM(revenue), 0) DESC)
                                                                    AS margin_rank
FROM fct_sales
GROUP BY product_line;


-- -----------------------------------------------------------------------------
-- Regional sales efficiency
-- Resume KPI #2
-- Revenue / store, profit / store, ranked.
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS kpi_regional_efficiency;
CREATE VIEW kpi_regional_efficiency AS
SELECT
    region,
    country,
    n_stores,
    total_revenue,
    total_profit,
    revenue_per_store,
    profit_per_store,
    efficiency_rank
FROM mart_regional_efficiency
ORDER BY efficiency_rank;


-- -----------------------------------------------------------------------------
-- Seasonal demand forecast (4-week moving average + YoY)
-- Resume KPI #3
--
-- Forecast logic: project the next 4 weeks per product_line as the most recent
-- 4-week moving average value blended (60/40) with the same-week prior-year
-- units to capture seasonality. SQLite-only, no external libraries.
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS kpi_seasonal_demand;
CREATE VIEW kpi_seasonal_demand AS
SELECT
    product_line,
    year,
    week_of_year,
    week_start,
    units,
    units_ma_4w,
    units_prior_year,
    yoy_growth_pct,
    -- Naive blended forecast for the *next* observed period.
    ROUND(
        CASE
            WHEN units_prior_year IS NOT NULL
                THEN 0.6 * units_ma_4w + 0.4 * units_prior_year
            ELSE units_ma_4w
        END, 2
    ) AS forecast_next_period
FROM mart_seasonal_demand;


-- -----------------------------------------------------------------------------
-- Store leaderboard (top-N store ranking)
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS kpi_store_leaderboard;
CREATE VIEW kpi_store_leaderboard AS
SELECT
    store_id,
    store_name,
    region,
    store_type,
    n_transactions,
    total_revenue,
    total_profit,
    profit_margin_pct,
    avg_basket_revenue,
    revenue_rank,
    region_rank,
    performance_quartile,
    CASE performance_quartile
        WHEN 1 THEN 'Top'
        WHEN 2 THEN 'Upper-Mid'
        WHEN 3 THEN 'Lower-Mid'
        WHEN 4 THEN 'Bottom'
    END AS quartile_label
FROM mart_store_performance
ORDER BY revenue_rank;


-- -----------------------------------------------------------------------------
-- Monthly revenue + YoY growth (uses LAG by 12 months)
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS kpi_revenue_trend;
CREATE VIEW kpi_revenue_trend AS
WITH monthly AS (
    SELECT
        strftime('%Y-%m', transaction_date) AS year_month,
        SUM(revenue) AS revenue,
        SUM(profit)  AS profit,
        SUM(quantity) AS units
    FROM fct_sales
    GROUP BY year_month
)
SELECT
    year_month,
    ROUND(revenue, 2) AS revenue,
    ROUND(profit,  2) AS profit,
    units,
    LAG(revenue, 12) OVER (ORDER BY year_month) AS revenue_prior_year,
    ROUND(
        CASE
            WHEN LAG(revenue, 12) OVER (ORDER BY year_month) > 0
            THEN (revenue - LAG(revenue, 12) OVER (ORDER BY year_month))
                 * 100.0 / LAG(revenue, 12) OVER (ORDER BY year_month)
            ELSE NULL
        END, 2
    ) AS yoy_growth_pct
FROM monthly;
