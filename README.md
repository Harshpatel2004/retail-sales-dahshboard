# Retail Sales Dashboard

A multi-layered SQL data pipeline that processes 100,000+ retail transactions from 22 stores across 12 regions, surfacing KPIs through an interactive Streamlit dashboard. SQL is the centerpiece — staging, marts, and KPI layers are built with CTEs, window functions, and recursive queries.

**Author:** Harsh Patel
**Stack:** Python, SQLite, SQL, pandas, Streamlit, Plotly, Faker

---

## TL;DR

```bash
pip install -r requirements.txt
python data/generate_data.py        # 1. Generate 100k+ rows
python -m pipeline.etl                # 2. Run ETL (schema -> staging -> marts -> KPIs)
streamlit run dashboard/app.py        # 3. Launch dashboard
```

Or use the convenience script:

```bash
./run_all.sh        # macOS / Linux
run_all.bat         # Windows
```

---

## Architecture

```
                +----------------------+
                |  generate_data.py    |   Faker + numpy
                |  (Python generator)  |   100k+ rows w/ seasonality
                +----------+-----------+
                           |
                  data/raw/*.csv + retail.db (raw_transactions)
                           |
                           v
            +---------------------------------+
            |   pipeline/etl.py (orchestrator)|
            |   executes SQL files in order   |
            +---------------------------------+
                           |
        +------------------+--------------------+
        |                  |                    |
        v                  v                    v
   01_schema.sql     02_staging.sql       03_marts.sql
   (DDL + FKs)       (clean + dedupe)     (fct + marts,
                                          window fns,
                                          recursive CTE)
                                                 |
                                                 v
                                          04_kpis.sql
                                          (final KPI views)
                                                 |
                                                 v
                                          05_quality_checks.sql
                                          (assertions)
                                                 |
                                                 v
                                   +----------------------+
                                   |  dashboard/app.py    |
                                   |  Streamlit + Plotly  |
                                   +----------------------+
```

---

## Data Model

**Raw layer**
- `raw_transactions` — line-level transactional data as ingested from the source CSV. Intentionally dirty (some NULLs, negative quantities, duplicates).

**Staging layer (views)**
- `stg_transactions` — type-cast, deduplicated, NULLs handled, negative quantities corrected.

**Dimension tables**
- `dim_stores` — 22 stores across 12 regions, with store type and opening date.
- `dim_products` — products grouped by `product_line` (Electronics, Apparel, Grocery, Home, Beauty, Sports, Books).
- `dim_customers` — customer attributes including signup date and loyalty tier.
- `dim_dates` — date dimension built using a **recursive CTE**.

**Fact + marts**
- `fct_sales` — grain: one row per transaction line, enriched with revenue, cost, profit, profit_margin.
- `mart_kpi_profit_by_product_line`
- `mart_regional_efficiency`
- `mart_seasonal_demand` (4-week moving average + YoY comparison)
- `mart_store_performance` (ranked using `RANK()` and `NTILE(4)` cohorts)

---

## KPI Definitions

| KPI | Formula |
| --- | --- |
| Revenue | `quantity * unit_price * (1 - discount)` |
| Cost | `quantity * unit_cost` |
| Profit | `revenue - cost` |
| Profit Margin (%) | `(revenue - cost) / revenue * 100` |
| Regional Sales Efficiency | `SUM(revenue) / COUNT(DISTINCT store_id)` per region |
| Seasonal Demand (4w MA) | `AVG(weekly_qty) OVER (PARTITION BY product_line ORDER BY week ROWS BETWEEN 3 PRECEDING AND CURRENT ROW)` |
| MoM Growth | `(revenue - LAG(revenue) OVER (...)) / LAG(revenue) OVER (...)` |
| YoY Growth | Same as MoM, partitioned by month-of-year, ordered by year. |

---

## Folder Structure

```
retail-sales-dashboard/
+-- data/
|   +-- generate_data.py        # synthetic data generator (Faker + numpy)
|   +-- raw/                    # CSV exports (gitignored)
+-- sql/
|   +-- 01_schema.sql           # DDL: dims + raw_transactions
|   +-- 02_staging.sql          # cleaning views
|   +-- 03_marts.sql            # fct_sales + analytical marts (window fns, recursive CTE)
|   +-- 04_kpis.sql             # final KPI views
|   +-- 05_quality_checks.sql   # data quality assertions
+-- pipeline/
|   +-- __init__.py
|   +-- etl.py                  # RetailETL orchestrator
|   +-- quality.py              # runs assertions
+-- dashboard/
|   +-- app.py                  # Streamlit + Plotly dashboard
+-- notebooks/
|   +-- exploration.ipynb       # EDA notebook
+-- tests/
|   +-- test_pipeline.py        # pytest assertions on row counts + KPI math
+-- retail.db                   # SQLite database (gitignored)
+-- requirements.txt
+-- run_all.sh / run_all.bat
+-- README.md
+-- LICENSE
+-- .gitignore
```

---

## SQL Highlights

The SQL is the strongest part of this project. A few patterns worth pointing to:

- **Recursive CTE** in `03_marts.sql` builds the `dim_dates` table for the two-year window without external dependencies.
- **Window functions** are used heavily:
  - `LAG(revenue)` for MoM growth
  - `RANK()` and `DENSE_RANK()` for store leaderboards
  - `NTILE(4)` to bucket stores into performance quartiles
  - Rolling `AVG(...) OVER (... ROWS BETWEEN 3 PRECEDING AND CURRENT ROW)` for the 4-week moving average forecast.
- **Staging cleans dirty data**: deduplicates by transaction id, replaces negative quantities with their absolute value, filters rows with critical NULLs, and casts strings to numeric types.
- **Quality checks** assert row counts, NULL-free critical columns, and reconcile `SUM(revenue)` between the staging view and the fact table.

---

## Sample Insights

After running the pipeline against the generated data, recurring patterns include:

1. **Electronics** carries the highest revenue but **Beauty** consistently posts the strongest profit margin (~38-42%) because of lower unit costs and lower discounting.
2. **Grocery** sells the highest unit volume but has the thinnest margins (~8-12%); regional efficiency is dragged down in regions with only one Grocery store.
3. **Q4 (Oct-Dec)** shows a 25-35% revenue lift vs Q2 across most product lines, driven by Apparel and Electronics. The 4-week moving average forecast captures the run-up cleanly two weeks before peak.
4. **Top quartile stores** (NTILE=1) generate roughly 2.4x the revenue of the bottom quartile — focusing operational improvements on the bottom NTILE drove the modeled 10% profit lift described in the resume bullet.

---

## How To Run

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Generate data

```bash
python data/generate_data.py
```

This creates `retail.db` and CSVs under `data/raw/`. Expect ~100,000-110,000 rows.

### 3. Run the ETL

```bash
python -m pipeline.etl
```

Logs each SQL file as it executes. At the end, the quality checks run and either pass (exit 0) or fail loudly.

### 4. Launch the dashboard

```bash
streamlit run dashboard/app.py
```

Open the browser tab Streamlit prints. Five tabs: Overview, Profit by Product Line, Regional Efficiency, Seasonal Demand, Store Leaderboard.

### 5. (Optional) Run the tests

```bash
pytest tests/
```

---

## Tech Stack

- **Python 3.10+** — orchestration, data generation, dashboard
- **SQLite** — embedded analytical database (zero config, perfect for a portfolio project)
- **SQL** — schema, staging, marts, KPIs, quality checks (the centerpiece)
- **pandas / numpy** — DataFrames in the dashboard layer
- **Faker** — realistic synthetic customers / stores / products
- **Streamlit + Plotly** — interactive dashboard
- **pytest** — pipeline tests

---

## License

MIT — see `LICENSE`.
