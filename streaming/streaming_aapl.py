"""Simulated 5-minute streaming of AAPL 1-minute bars from the Massive API.

Each pull covers [sim_now - 1h, sim_now]; sim_now advances 5 minutes per pull on a
completed past trading day, since the free tier blocks current-day bars.
Run with spark-submit on the Dataproc master; the API key is read from MASSIVE_API_KEY.
"""
import argparse
import os
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import (DoubleType, StringType, StructField, StructType,
                               TimestampType)

BASE_URL = "https://api.massive.com"
MA_MINUTES = 30

BAR_SCHEMA = StructType([
    StructField("Stock Name", StringType()),
    StructField("UTC Timestamp", TimestampType()),
    StructField("c", DoubleType()),
    StructField("l", DoubleType()),
    StructField("h", DoubleType()),
    StructField("o", DoubleType()),
    StructField("v", DoubleType()),
])
MA_SCHEMA = StructType([
    StructField("Datetime", TimestampType()),
    StructField("c_MA", DoubleType()),
    StructField("l_MA", DoubleType()),
    StructField("h_MA", DoubleType()),
    StructField("o_MA", DoubleType()),
    StructField("v_MA", DoubleType()),
])


def to_ms(dt):
    return int(dt.timestamp() * 1000)


def pull_bars(ticker, start, end, api_key):
    """Return 1-minute bars of ticker in [start, end] as rows matching BAR_SCHEMA."""
    url = (f"{BASE_URL}/v2/aggs/ticker/{ticker}/range/1/minute/"
           f"{to_ms(start)}/{to_ms(end)}")
    response = requests.get(
        url, params={"adjusted": "true", "sort": "asc", "limit": 5000, "apiKey": api_key})
    response.raise_for_status()
    return [
        (ticker, datetime.fromtimestamp(bar["t"] / 1000, tz=timezone.utc),
         float(bar["c"]), float(bar["l"]), float(bar["h"]), float(bar["o"]), float(bar["v"]))
        for bar in response.json().get("results", [])
    ]


def upsert(state, new, keys):
    """Anti-join drops rows re-delivered by the new pull, then the new rows are appended."""
    return state.join(new.select(*keys), on=keys, how="left_anti").unionByName(new)


def moving_average(bars):
    """Trailing MA_MINUTES-minute average per bar; only full windows are kept."""
    window = (Window.partitionBy("Stock Name")
              .orderBy(F.col("UTC Timestamp").cast("long"))
              .rangeBetween(-(MA_MINUTES - 1) * 60, 0))
    first_ts = bars.agg(F.min("UTC Timestamp")).first()[0]
    full_from = first_ts + timedelta(minutes=MA_MINUTES - 1)
    averaged = bars.select(
        F.col("UTC Timestamp").alias("Datetime"),
        *[F.avg(c).over(window).alias(f"{c}_MA") for c in ["c", "l", "h", "o", "v"]])
    return averaged.where(F.col("Datetime") >= F.lit(full_from))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", default="AAPL")
    parser.add_argument("--day", required=True, help="completed trading day, YYYY-MM-DD")
    parser.add_argument("--first-pull-et", default="11:00",
                        help="simulated clock of the first pull (US/Eastern, HH:MM)")
    parser.add_argument("--pulls", type=int, default=7)
    parser.add_argument("--step-minutes", type=int, default=5)
    parser.add_argument("--wait-seconds", type=int, default=300,
                        help="real wait between pulls; use 15 for a quick test run")
    args = parser.parse_args()

    api_key = os.environ["MASSIVE_API_KEY"]
    sim_now = datetime.fromisoformat(f"{args.day}T{args.first_pull_et}").replace(
        tzinfo=ZoneInfo("America/New_York"))

    spark = (SparkSession.builder.appName("aapl-streaming")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "4").getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    bars = spark.createDataFrame([], BAR_SCHEMA)
    averages = spark.createDataFrame([], MA_SCHEMA)

    for i in range(args.pulls):
        start = sim_now - timedelta(hours=1)
        rows = pull_bars(args.ticker, start, sim_now, api_key)
        print(f"pull {i + 1}/{args.pulls}: window {start.astimezone(timezone.utc):%H:%M}"
              f"-{sim_now.astimezone(timezone.utc):%H:%M} UTC, {len(rows)} bars")

        new = spark.createDataFrame(rows, BAR_SCHEMA)
        bars = upsert(bars, new, ["Stock Name", "UTC Timestamp"]).cache()
        averages = upsert(averages, moving_average(bars), ["Datetime"]).cache()
        print(f"stream dataframe rows: {bars.count()}, moving-average rows: {averages.count()}")
        averages.orderBy(F.desc("Datetime")).show(3, truncate=False)

        if i < args.pulls - 1:
            sim_now += timedelta(minutes=args.step_minutes)
            time.sleep(args.wait_seconds)

    final_bars = bars.orderBy("UTC Timestamp")
    final_ma = averages.orderBy("Datetime")
    print("streamed data")
    final_bars.show(final_bars.count(), truncate=False)
    print("moving averages")
    final_ma.show(final_ma.count(), truncate=False)
    spark.stop()


if __name__ == "__main__":
    main()
