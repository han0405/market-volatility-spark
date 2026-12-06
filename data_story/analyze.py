"""Compute Q2 metrics from data/daily_ohlcv.csv and write CSV/JSON outputs."""
import json
from pathlib import Path

import pandas as pd

TICKERS = ["NVDA", "TSLA", "SPY"]
THRESHOLDS = [2.0, 3.0, 4.0]

HERE = Path(__file__).resolve().parent
DAILY_CSV = HERE / "data" / "daily_ohlcv.csv"
OUT_DIR = HERE / "output"


def add_metrics(daily):
    daily = daily.sort_values(["Ticker", "Date"]).copy()
    close_0 = daily.groupby("Ticker")["Close"].transform("first")
    daily["Index"] = 100 * daily["Close"] / close_0
    daily["Swing_pct"] = 100 * (daily["High"] - daily["Low"]) / daily["Open"]
    # Baseline uses only earlier dates in the window, so no ranking sees future data.
    prior_avg = daily.groupby("Ticker")["Swing_pct"].transform(lambda s: s.shift(1).expanding().mean())
    daily["Prior_days"] = daily.groupby("Ticker").cumcount()
    daily["Prior_avg_swing_pct"] = prior_avg
    daily["Swing_vs_prior_avg"] = daily["Swing_pct"] / prior_avg
    for tau in THRESHOLDS:
        daily[f"Alert_{tau:g}"] = daily["Swing_pct"] >= tau
    return daily


def summarize(daily):
    rows = []
    for ticker in TICKERS:
        group = daily[daily["Ticker"] == ticker]
        close_0, close_last = group["Close"].iloc[0], group["Close"].iloc[-1]
        row = {
            "Ticker": ticker,
            "First_date": group["Date"].iloc[0],
            "Last_date": group["Date"].iloc[-1],
            "N_dates": len(group),
            "Close_0": close_0,
            "Close_last": close_last,
            "Window_return_pct": 100 * (close_last - close_0) / close_0,
            "Avg_daily_swing_pct": group["Swing_pct"].mean(),
            "Max_swing_pct": group["Swing_pct"].max(),
            "Max_swing_date": group.loc[group["Swing_pct"].idxmax(), "Date"],
        }
        for tau in THRESHOLDS:
            row[f"Alert_days_{tau:g}"] = int(group[f"Alert_{tau:g}"].sum())
        rows.append(row)
    return pd.DataFrame(rows)


def workload(daily):
    rows = []
    for tau in THRESHOLDS:
        alerts = daily[daily[f"Alert_{tau:g}"]]
        per_date = alerts.groupby("Date")["Ticker"].apply(list)
        multi = per_date[per_date.str.len() > 1]
        rows.append({
            "Threshold_pct": tau,
            "Asset_alerts": len(alerts),
            "Distinct_alert_dates": len(per_date),
            "Multi_asset_dates": len(multi),
            "Unreviewed_same_day": int((per_date.str.len() - 1).sum()),
            "Multi_asset_detail": "; ".join(f"{d}: {'+'.join(t)}" for d, t in multi.items()),
        })
    return pd.DataFrame(rows)


def review_priority(pending):
    """Rank pending tickers by swing relative to their prior-day average; on the
    first date no history exists, so every candidate is ranked by raw swing."""
    items = [a for alerts in pending.values() for a in alerts]
    field = "Swing_pct" if any(pd.isna(a["Swing_vs_prior_avg"]) for a in items) else "Swing_vs_prior_avg"
    return max(pending, key=lambda t: max(a[field] for a in pending[t]))


def review_schedule(daily, tau):
    """One review per trading day; a reviewed ticker clears all of its pending
    alerts; the rest carry to the next trading day."""
    dates = sorted(daily["Date"].unique())
    position = {d: i for i, d in enumerate(dates)}
    alerts = daily[daily["Swing_pct"] >= tau]
    pending, rows = {}, []
    for date in dates:
        for _, a in alerts[alerts["Date"] == date].iterrows():
            pending.setdefault(a["Ticker"], []).append(a)
        if not pending:
            continue
        ticker = review_priority(pending)
        for a in pending.pop(ticker):
            rows.append({
                "Threshold_pct": tau, "Alert_date": a["Date"], "Ticker": ticker,
                "Swing_pct": a["Swing_pct"], "Swing_vs_prior_avg": a["Swing_vs_prior_avg"],
                "Review_date": date, "Delay_trading_days": position[date] - position[a["Date"]],
            })
    for ticker, items in pending.items():
        for a in items:
            rows.append({"Threshold_pct": tau, "Alert_date": a["Date"], "Ticker": ticker,
                         "Swing_pct": a["Swing_pct"], "Swing_vs_prior_avg": a["Swing_vs_prior_avg"],
                         "Review_date": None, "Delay_trading_days": None})
    return pd.DataFrame(rows).sort_values(["Alert_date", "Ticker"])


def add_review_outcomes(load, schedules):
    for tau, schedule in schedules.items():
        delay = schedule["Delay_trading_days"]
        mask = load["Threshold_pct"] == tau
        load.loc[mask, "Reviewed_same_day"] = int((delay == 0).sum())
        load.loc[mask, "Reviewed_next_day"] = int((delay == 1).sum())
        load.loc[mask, "Reviewed_later"] = int((delay > 1).sum())
        load.loc[mask, "Never_reviewed"] = int(delay.isna().sum())
        load.loc[mask, "Max_delay_days"] = delay.max()
    return load


def main():
    OUT_DIR.mkdir(exist_ok=True)
    daily = add_metrics(pd.read_csv(DAILY_CSV))
    summary = summarize(daily)
    schedules = {tau: review_schedule(daily, tau) for tau in THRESHOLDS}
    load = add_review_outcomes(workload(daily), schedules)
    schedule = pd.concat(schedules.values(), ignore_index=True)

    daily.to_csv(OUT_DIR / "daily_metrics.csv", index=False)
    summary.to_csv(OUT_DIR / "summary.csv", index=False)
    load.to_csv(OUT_DIR / "threshold_workload.csv", index=False)
    schedule.to_csv(OUT_DIR / "review_schedule.csv", index=False)
    (OUT_DIR / "story_data.json").write_text(json.dumps({
        "thresholds": THRESHOLDS,
        "daily": daily.astype(object).where(daily.notna(), None).to_dict(orient="records"),
        "summary": summary.to_dict(orient="records"),
        "workload": load.to_dict(orient="records"),
        "review_schedule": schedule.astype(object).where(schedule.notna(), None).to_dict(orient="records"),
    }, indent=1))

    with pd.option_context("display.width", 250, "display.max_columns", None):
        print(summary.round(2).to_string(index=False))
        print(load.drop(columns="Multi_asset_detail").to_string(index=False))
        print(schedules[3.0].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
