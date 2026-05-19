@echo off
setlocal

cd /d "%~dp0"

echo ==^> Installing requirements
pip install -r requirements.txt || goto :err

echo ==^> Generating synthetic retail dataset
python data\generate_data.py || goto :err

echo ==^> Running ETL pipeline
python -m pipeline.etl || goto :err

echo ==^> Running data quality checks
python -m pipeline.quality || goto :err

echo ==^> Launching Streamlit dashboard on http://localhost:8501
streamlit run dashboard\app.py
goto :eof

:err
echo Pipeline step failed.
exit /b 1
