#!/usr/bin/env bash
# Full pipeline: generate data -> run ETL -> launch dashboard.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

echo "==> Installing requirements"
pip install -r requirements.txt

echo "==> Generating synthetic retail dataset"
python data/generate_data.py

echo "==> Running ETL pipeline"
python -m pipeline.etl

echo "==> Running data quality checks"
python -m pipeline.quality

echo "==> Launching Streamlit dashboard on http://localhost:8501"
streamlit run dashboard/app.py
