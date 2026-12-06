"""Fetch NVDA, TSLA, SPY daily bars from Yahoo Finance for 2026-08-21 to 2026-10-02."""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

TICKERS = ["NVDA", "TSLA", "SPY"]
START, END = "2026-08-21", "2026-10-03"  # end is exclusive
FIRST_DATE, LAST_DATE = "2026-08-21", "2026-10-02"
EXPECTED_DATES = 30
MAX_ATTEMPTS = 3
QUERY = dict(start=START, end=END, interval="1d", auto_adjust=False, back_adjust=False,
             repair=False, rounding=False, prepost=False, actions=False)
FIELDS = ["Open", "High", "Low", "Close", "Volume"]

DATA_DIR = Path(__file__).resolve().parent / "data"
RAW_CSV = DATA_DIR / "raw_yfinance.csv"
DAILY_CSV = DATA_DIR / "daily_ohlcv.csv"
META_JSON = DATA_DIR / "fetch_metadata.json"


def to_trading_date(index):
    index = pd.DatetimeIndex(index)
    if index.tz is not None:
        index = index.tz_convert("America/New_York").tz_localize(None)
    return index.strftime("%Y-%m-%d")


def fetch_one(ticker):
    frame = yf.download(ticker, progress=False, multi_level_index=False, **QUERY)
    frame = frame.reset_index()
    frame.insert(0, "Ticker", ticker)
    frame["Date"] = to_trading_date(frame["Date"])
    return frame


def validate(daily):
    problems = []
    for ticker, group in daily.groupby("Ticker"):
        if len(group) != EXPECTED_DATES:
            problems.append(f"{ticker}: {len(group)} dates")
        if group["Date"].min() != FIRST_DATE or group["Date"].max() != LAST_DATE:
            problems.append(f"{ticker}: covers {group['Date'].min()} to {group['Date'].max()}")
    if not np.isfinite(daily[FIELDS].to_numpy(dtype=float)).all():
        problems.append("non-finite values")
    if daily.duplicated(["Ticker", "Date"]).any():
        problems.append("duplicate ticker/date keys")
    return problems


def main():
    DATA_DIR.mkdir(exist_ok=True)
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    raw_frames, attempts = [], {}
    for ticker in TICKERS:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            frame = fetch_one(ticker)
            if len(frame) == EXPECTED_DATES:
                break
        attempts[ticker] = attempt
        raw_frames.append(frame)
    raw = pd.concat(raw_frames, ignore_index=True)
    raw.to_csv(RAW_CSV, index=False)

    daily = (raw[["Date", "Ticker", *FIELDS]]
             .query("@FIRST_DATE <= Date <= @LAST_DATE")
             .drop_duplicates(["Ticker", "Date"], keep="last")
             .sort_values(["Ticker", "Date"])
             .reset_index(drop=True))
    problems = validate(daily)
    daily.to_csv(DAILY_CSV, index=False, float_format="%.17g")

    META_JSON.write_text(json.dumps({
        "provider": "Yahoo Finance via yfinance",
        "yfinance_version": yf.__version__,
        "pandas_version": pd.__version__,
        "retrieved_at_utc": retrieved_at,
        "query": QUERY,
        "tickers": TICKERS,
        "retained_window": [FIRST_DATE, LAST_DATE],
        "attempts": attempts,
        "rows_per_ticker": daily.groupby("Ticker").size().to_dict(),
        "validation_problems": problems,
    }, indent=2))

    print(f"retrieved {retrieved_at}, yfinance {yf.__version__}")
    print(daily.groupby("Ticker")["Date"].agg(["count", "min", "max"]).to_string())
    print("validation:", problems or "passed")


if __name__ == "__main__":
    main()
