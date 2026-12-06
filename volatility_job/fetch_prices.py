"""Download one year of daily prices for the watchlist into a single long-format CSV."""
import argparse
from pathlib import Path

import pandas as pd
import yfinance as yf

TICKERS = ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "JPM", "XOM", "SPY"]


def fetch(tickers, period):
    frames = []
    for ticker in tickers:
        history = yf.Ticker(ticker).history(period=period, auto_adjust=False)
        history = history.dropna(subset=["Close"]).reset_index()
        history = history[["Date", "Open", "High", "Low", "Close", "Volume"]]
        history["Date"] = pd.to_datetime(history["Date"]).dt.date
        history.insert(0, "Ticker", ticker)
        frames.append(history)
    return pd.concat(frames, ignore_index=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="output/prices.csv")
    parser.add_argument("--period", default="1y")
    args = parser.parse_args()

    prices = fetch(TICKERS, args.period)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    prices.to_csv(args.out, index=False)
    print(f"saved {len(prices)} rows for {prices['Ticker'].nunique()} tickers to {args.out}")


if __name__ == "__main__":
    main()
