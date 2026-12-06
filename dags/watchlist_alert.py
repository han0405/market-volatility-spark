import logging
from datetime import datetime
from pathlib import Path

import pandas as pd
import yfinance as yf
from airflow import DAG
from airflow.operators.python import PythonOperator

log = logging.getLogger(__name__)

TICKERS = ["NVDA", "TSLA", "SPY"]
ALERT_THRESHOLD_PCT = 3.0
TRADING_DAYS = 30

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "dags_output"
PRICES_CSV = OUTPUT_DIR / "watchlist_prices.csv"
SUMMARY_CSV = OUTPUT_DIR / "watchlist_summary.csv"


def add_swing(prices):
    prices["Swing_pct"] = (prices["High"] - prices["Low"]) / prices["Open"] * 100
    return prices


def fetch_data():
    OUTPUT_DIR.mkdir(exist_ok=True)
    frames = []
    for ticker in TICKERS:
        history = yf.Ticker(ticker).history(period="3mo", auto_adjust=False)
        history = history.dropna(subset=["Close"]).tail(TRADING_DAYS)
        history = history.reset_index()[["Date", "Open", "High", "Low", "Close"]]
        history["Date"] = pd.to_datetime(history["Date"]).dt.date
        history.insert(0, "Ticker", ticker)
        frames.append(history)
    pd.concat(frames).to_csv(PRICES_CSV, index=False)
    log.info("saved %s", PRICES_CSV)


def summarize():
    prices = add_swing(pd.read_csv(PRICES_CSV))
    rows = []
    for ticker, group in prices.groupby("Ticker", sort=False):
        first_close, last_close = group["Close"].iloc[0], group["Close"].iloc[-1]
        rows.append({
            "Ticker": ticker,
            "Return_30d_pct": (last_close - first_close) / first_close * 100,
            "Avg_Daily_Swing_pct": group["Swing_pct"].mean(),
        })
    summary = pd.DataFrame(rows).round(2)
    summary.to_csv(SUMMARY_CSV, index=False)
    log.info("\n%s", summary.to_string(index=False))


def check_alerts():
    prices = add_swing(pd.read_csv(PRICES_CSV))
    latest = prices.groupby("Ticker", sort=False).tail(1)
    alerts = latest[latest["Swing_pct"] >= ALERT_THRESHOLD_PCT]
    for _, row in alerts.iterrows():
        log.warning("ALERT: %s experienced high volatility (%.1f%% swing) on %s",
                    row["Ticker"], row["Swing_pct"], row["Date"])
    if alerts.empty:
        log.info("All assets traded within normal volatility ranges.")


with DAG(
    dag_id="watchlist_alert",
    start_date=datetime(2026, 10, 1),
    schedule=None,
    catchup=False,
    tags=["market-volatility"],
) as dag:
    fetch = PythonOperator(task_id="fetch_data", python_callable=fetch_data)
    summary = PythonOperator(task_id="analytics_summary", python_callable=summarize)
    alert = PythonOperator(task_id="alert", python_callable=check_alerts)

    fetch >> summary >> alert
