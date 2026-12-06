import logging
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator

log = logging.getLogger(__name__)

PROJECT = Path(__file__).resolve().parents[1] / "volatility_job"
OUTPUT = PROJECT / "output"
PYTHON = sys.executable


def run(script):
    return f"cd '{PROJECT}' && '{PYTHON}' {script}"


def report():
    ranking = pd.read_csv(OUTPUT / "volatility_ranking.csv")
    anomalies = pd.read_csv(OUTPUT / "anomalies.csv")
    top = ranking.iloc[0]
    log.info("Most volatile now: %s (%.1f%% annualized 20-day volatility)",
             top["Ticker"], top["Latest_Vol_20d"] * 100)
    log.info("Anomaly days found: %d", len(anomalies))
    for _, row in anomalies.head(5).iterrows():
        log.warning("ANOMALY: %s on %s, return %.2f%%, z-score %.2f, volume x%.1f",
                    row["Ticker"], row["Date"], row["Return_pct"], row["Z_Score"],
                    row["Volume_Ratio"])


with DAG(
    dag_id="mini_market_report",
    start_date=datetime(2026, 10, 1),
    schedule="30 21 * * 1-5",
    catchup=False,
    tags=["market-volatility"],
) as dag:
    fetch = BashOperator(task_id="fetch_prices", bash_command=run("fetch_prices.py"))
    analyze = BashOperator(task_id="spark_analysis", bash_command=run("analyze_spark.py"))
    plot = BashOperator(task_id="plot_results", bash_command=run("plot_results.py"))
    summary = PythonOperator(task_id="report", python_callable=report)

    fetch >> analyze >> plot >> summary
