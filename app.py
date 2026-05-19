"""
Retail Sales Dashboard
======================
Streamlit + Plotly dashboard over retail.db. All numbers come from the SQL
KPI views built by pipeline/etl.py (sql/04_kpis.sql).

Run:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "retail.db"

st.set_page_config(
    page_title="Retail Sales Dashboard",
    layout="wide",
    page_icon=":bar_chart:",
)


# -----------------------------------------------------------------------------
# Data access
# -----------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def q(sql: str) -> pd.DataFrame:
    if not DB_PATH.exists():
        st.error(
            f"`{DB_PATH}` does not exist. Run:\n\n"
            "  1. `python data/generate_data.py`\n"
            "  2. `python -m pipeline.etl`"
        )
        st.stop()
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(sql, conn)


# -----------------------------------------------------------------------------
# Sidebar
# -----------------------------------------------------------------------------
st.sidebar.title("Retail Sales Dashboard")
st.sidebar.markdown(
    "Synthetic retail data warehouse demo.\n\n"
    "**Stack:** SQLite + SQL + Streamlit + Plotly\n\n"
    "All charts read from KPI views built by the SQL pipeline."
)

regions = q("SELECT DISTINCT region FROM dim_stores ORDER BY region")["region"].tolist()
product_lines = q("SELECT DISTINCT product_line FROM dim_products ORDER BY product_line")["product_line"].tolist()

selected_regions = st.sidebar.multiselect("Filter regions", regions, default=regions)
selected_lines = st.sidebar.multiselect("Filter product lines", product_lines, default=product_lines)

region_filter = "(" + ",".join(f"'{r}'" for r in selected_regions) + ")" if selected_regions else "('__none__')"
line_filter = "(" + ",".join(f"'{l}'" for l in selected_lines) + ")" if selected_lines else "('__none__')"


# -----------------------------------------------------------------------------
# Header KPIs
# -----------------------------------------------------------------------------
overview = q(f"""
    SELECT
        COUNT(*)                                                 AS total_transactions,
        COUNT(DISTINCT store_id)                                 AS active_stores,
        COUNT(DISTINCT region)                                   AS active_regions,
        SUM(revenue)                                             AS total_revenue,
        SUM(profit)                                              AS total_profit,
        CASE WHEN SUM(revenue) > 0
             THEN SUM(profit) * 100.0 / SUM(revenue) ELSE 0 END  AS profit_margin_pct
    FROM fct_sales
    WHERE region IN {region_filter} AND product_line IN {line_filter}
""").iloc[0]

st.title("Retail Sales Dashboard")
st.caption("Multi-layered SQL pipeline -> KPI views -> Streamlit visuals")

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Transactions", f"{int(overview['total_transactions']):,}")
k2.metric("Active Stores", int(overview["active_stores"]))
k3.metric("Revenue", f"${overview['total_revenue']:,.0f}")
k4.metric("Profit", f"${overview['total_profit']:,.0f}")
k5.metric("Profit Margin", f"{overview['profit_margin_pct']:.1f}%")

st.divider()


# -----------------------------------------------------------------------------
# Tabs
# -----------------------------------------------------------------------------
tab_overview, tab_line, tab_region, tab_season, tab_stores = st.tabs([
    "Overview",
    "Profit by Product Line",
    "Regional Efficiency",
    "Seasonal Demand",
    "Store Leaderboard",
])


# ---- Overview ---------------------------------------------------------------
with tab_overview:
    st.subheader("Monthly revenue and YoY growth")
    trend = q(f"""
        WITH monthly AS (
            SELECT
                strftime('%Y-%m', transaction_date) AS year_month,
                SUM(revenue) AS revenue,
                SUM(profit)  AS profit
            FROM fct_sales
            WHERE region IN {region_filter} AND product_line IN {line_filter}
            GROUP BY year_month
        )
        SELECT
            year_month,
            ROUND(revenue, 2) AS revenue,
            ROUND(profit,  2) AS profit,
            LAG(revenue, 12) OVER (ORDER BY year_month) AS revenue_prior_year
        FROM monthly
        ORDER BY year_month
    """)
    if not trend.empty:
        fig = go.Figure()
        fig.add_trace(go.Bar(x=trend["year_month"], y=trend["revenue"], name="Revenue", marker_color="#3b82f6"))
        fig.add_trace(go.Scatter(x=trend["year_month"], y=trend["profit"], name="Profit",
                                  mode="lines+markers", line=dict(color="#10b981", width=3)))
        fig.update_layout(barmode="group", height=420,
                          xaxis_title="Month", yaxis_title="USD",
                          legend=dict(orientation="h", y=1.1))
        st.plotly_chart(fig, use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Revenue by Payment Method")
        pay = q(f"""
            SELECT payment_method, SUM(revenue) AS revenue
            FROM fct_sales
            WHERE region IN {region_filter} AND product_line IN {line_filter}
            GROUP BY payment_method
            ORDER BY revenue DESC
        """)
        st.plotly_chart(px.pie(pay, names="payment_method", values="revenue", hole=0.45),
                        use_container_width=True)
    with c2:
        st.subheader("Revenue by Day of Week")
        dow = q(f"""
            SELECT
                CASE CAST(strftime('%w', transaction_date) AS INTEGER)
                  WHEN 0 THEN 'Sun' WHEN 1 THEN 'Mon' WHEN 2 THEN 'Tue'
                  WHEN 3 THEN 'Wed' WHEN 4 THEN 'Thu' WHEN 5 THEN 'Fri'
                  WHEN 6 THEN 'Sat'
                END AS dow,
                CAST(strftime('%w', transaction_date) AS INTEGER) AS dow_idx,
                SUM(revenue) AS revenue
            FROM fct_sales
            WHERE region IN {region_filter} AND product_line IN {line_filter}
            GROUP BY dow, dow_idx
            ORDER BY dow_idx
        """)
        st.plotly_chart(px.bar(dow, x="dow", y="revenue", color="revenue",
                               color_continuous_scale="Blues"),
                        use_container_width=True)


# ---- Profit by Product Line --------------------------------------------------
with tab_line:
    st.subheader("Profit margin by product line")
    by_line = q(f"""
        SELECT
            product_line,
            ROUND(SUM(revenue), 2)                                AS revenue,
            ROUND(SUM(profit),  2)                                AS profit,
            ROUND(SUM(profit)*100.0/NULLIF(SUM(revenue),0), 2)    AS profit_margin_pct,
            SUM(quantity)                                          AS total_units
        FROM fct_sales
        WHERE region IN {region_filter} AND product_line IN {line_filter}
        GROUP BY product_line
        ORDER BY profit DESC
    """)

    c1, c2 = st.columns([2, 1])
    with c1:
        fig = px.bar(by_line, x="product_line", y="profit",
                     color="profit_margin_pct",
                     color_continuous_scale="Greens",
                     hover_data=["revenue", "profit_margin_pct", "total_units"])
        fig.update_layout(height=420, xaxis_title="", yaxis_title="Profit ($)")
        st.plotly_chart(fig, use_container_width=True)
    with c2:
        st.dataframe(by_line, use_container_width=True, hide_index=True)

    st.subheader("MoM revenue growth by product line")
    mom = q(f"""
        SELECT product_line, year_month, revenue, revenue_growth_mom_pct
        FROM mart_kpi_profit_by_product_line
        WHERE product_line IN {line_filter}
        ORDER BY year_month
    """)
    if not mom.empty:
        st.plotly_chart(
            px.line(mom, x="year_month", y="revenue_growth_mom_pct",
                    color="product_line", markers=True,
                    labels={"revenue_growth_mom_pct": "MoM growth (%)", "year_month": "Month"}),
            use_container_width=True,
        )


# ---- Regional Efficiency -----------------------------------------------------
with tab_region:
    st.subheader("Regional sales efficiency (revenue per store)")
    reg = q(f"""
        SELECT
            region, country, n_stores,
            total_revenue, total_profit,
            revenue_per_store, profit_per_store, efficiency_rank
        FROM mart_regional_efficiency
        WHERE region IN {region_filter}
        ORDER BY revenue_per_store DESC
    """)
    c1, c2 = st.columns([2, 1])
    with c1:
        fig = px.bar(reg, x="region", y="revenue_per_store",
                     color="country",
                     hover_data=["n_stores", "total_revenue", "profit_per_store", "efficiency_rank"])
        fig.update_layout(height=440, xaxis_title="", yaxis_title="Revenue per Store ($)")
        fig.update_xaxes(tickangle=-30)
        st.plotly_chart(fig, use_container_width=True)
    with c2:
        st.dataframe(reg, use_container_width=True, hide_index=True)

    st.subheader("Profit per store by region")
    fig2 = px.bar(reg, x="region", y="profit_per_store",
                  color="profit_per_store", color_continuous_scale="RdYlGn")
    fig2.update_xaxes(tickangle=-30)
    st.plotly_chart(fig2, use_container_width=True)


# ---- Seasonal Demand ---------------------------------------------------------
with tab_season:
    st.subheader("4-week moving average by product line")
    season = q(f"""
        SELECT product_line, week_start, units, units_ma_4w, yoy_growth_pct
        FROM mart_seasonal_demand
        WHERE product_line IN {line_filter}
        ORDER BY week_start
    """)
    if not season.empty:
        line_choice = st.selectbox("Product line", sorted(season["product_line"].unique()))
        sub = season[season["product_line"] == line_choice].copy()

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=sub["week_start"], y=sub["units"],
                                 name="Weekly units", mode="lines",
                                 line=dict(color="#94a3b8", width=1)))
        fig.add_trace(go.Scatter(x=sub["week_start"], y=sub["units_ma_4w"],
                                 name="4-week MA", mode="lines",
                                 line=dict(color="#ef4444", width=3)))
        fig.update_layout(height=420, xaxis_title="Week", yaxis_title="Units sold",
                          legend=dict(orientation="h", y=1.1))
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("Year-over-year change")
        yoy_clean = sub.dropna(subset=["yoy_growth_pct"])
        if not yoy_clean.empty:
            fig2 = px.bar(yoy_clean, x="week_start", y="yoy_growth_pct",
                          color="yoy_growth_pct",
                          color_continuous_scale="RdYlGn")
            fig2.update_layout(height=320, xaxis_title="Week", yaxis_title="YoY growth (%)")
            st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("Need >= 53 weeks of data for YoY comparison on this product line.")


# ---- Store Leaderboard -------------------------------------------------------
with tab_stores:
    st.subheader("Store leaderboard")
    board = q(f"""
        SELECT
            l.store_id, l.store_name, l.region, l.store_type,
            l.n_transactions, l.total_revenue, l.total_profit,
            l.profit_margin_pct, l.avg_basket_revenue,
            l.revenue_rank, l.region_rank,
            l.performance_quartile, l.quartile_label
        FROM kpi_store_leaderboard l
        WHERE l.region IN {region_filter}
        ORDER BY l.revenue_rank
    """)
    st.dataframe(board, use_container_width=True, hide_index=True)

    st.subheader("Performance quartile distribution")
    qc = (board.groupby("quartile_label")["total_revenue"].sum()
                .reset_index()
                .sort_values("total_revenue", ascending=False))
    st.plotly_chart(
        px.bar(qc, x="quartile_label", y="total_revenue",
               color="quartile_label",
               color_discrete_sequence=px.colors.qualitative.Set2),
        use_container_width=True,
    )

st.divider()
st.caption("Built by Harsh Patel - retail-sales-dashboard")
