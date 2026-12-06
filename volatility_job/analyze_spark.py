"""Spark analysis: rolling volatility, return anomalies and cross-stock correlation."""
import argparse
from pathlib import Path

import pandas as pd
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.stat import Correlation
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

LOOKBACK = 20
Z_THRESHOLD = 3.0
TRADING_DAYS_PER_YEAR = 252


def add_features(prices):
    """Daily return, annualized rolling volatility, and z-score vs the previous LOOKBACK days.

    Rows whose look-back window is not yet full (the first ~LOOKBACK days of each ticker)
    are dropped, because a short window understates the std and inflates the z-score.
    """
    by_day = Window.partitionBy("Ticker").orderBy("Date")
    past = by_day.rowsBetween(-LOOKBACK, -1)
    recent = by_day.rowsBetween(-(LOOKBACK - 1), 0)

    return (prices
            .withColumn("Return", F.col("Close") / F.lag("Close").over(by_day) - 1)
            .withColumn("Vol_20d", F.stddev("Return").over(recent) * (TRADING_DAYS_PER_YEAR ** 0.5))
            .withColumn("Past_Mean", F.avg("Return").over(past))
            .withColumn("Past_Std", F.stddev("Return").over(past))
            .withColumn("Past_N", F.count("Return").over(past))
            .withColumn("Z_Score", (F.col("Return") - F.col("Past_Mean")) / F.col("Past_Std"))
            .withColumn("Volume_Ratio", F.col("Volume") / F.avg("Volume").over(past))
            .where(F.col("Past_N") == LOOKBACK)
            .dropna(subset=["Z_Score"]))


def volatility_ranking(features):
    latest_date = F.max("Date").over(Window.partitionBy("Ticker"))
    latest = (features.withColumn("Latest", latest_date)
              .where(F.col("Date") == F.col("Latest"))
              .select("Ticker", F.col("Vol_20d").alias("Latest_Vol_20d")))
    summary = features.groupBy("Ticker").agg(
        F.avg("Vol_20d").alias("Avg_Vol_20d"),
        F.max("Vol_20d").alias("Max_Vol_20d"),
        F.sum((F.abs("Z_Score") >= Z_THRESHOLD).cast("int")).alias("Anomaly_Days"))
    return summary.join(latest, "Ticker").orderBy(F.desc("Latest_Vol_20d"))


def correlation_matrix(features):
    returns = features.groupBy("Date").pivot("Ticker").agg(F.first("Return")).dropna()
    tickers = [c for c in returns.columns if c != "Date"]
    vectors = VectorAssembler(inputCols=tickers, outputCol="features").transform(returns)
    matrix = Correlation.corr(vectors, "features").head()[0].toArray()
    return tickers, matrix


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prices", default="output/prices.csv")
    parser.add_argument("--out-dir", default="output")
    args = parser.parse_args()

    spark = (SparkSession.builder.master("local[*]").appName("mini-market-anomaly")
             .config("spark.sql.shuffle.partitions", "4")
             .config("spark.sql.execution.arrow.pyspark.enabled", "false").getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    prices = spark.read.csv(args.prices, header=True, inferSchema=True)
    features = add_features(prices).cache()

    anomalies = (features.where(F.abs("Z_Score") >= Z_THRESHOLD)
                 .select("Ticker", "Date", (F.col("Return") * 100).alias("Return_pct"),
                         "Z_Score", "Volume_Ratio")
                 .orderBy(F.desc(F.abs("Z_Score"))))
    ranking = volatility_ranking(features)
    tickers, matrix = correlation_matrix(features)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    features.select("Ticker", "Date", "Close", "Return", "Vol_20d", "Z_Score") \
        .orderBy("Ticker", "Date").toPandas().to_csv(out / "daily_features.csv", index=False)
    anomalies.toPandas().round(3).to_csv(out / "anomalies.csv", index=False)
    ranking.toPandas().round(4).to_csv(out / "volatility_ranking.csv", index=False)
    pd.DataFrame(matrix, index=tickers, columns=tickers).round(3).to_csv(out / "correlation.csv")

    print("volatility ranking")
    ranking.show(truncate=False)
    print(f"anomalies (|z| >= {Z_THRESHOLD}): {anomalies.count()}")
    anomalies.show(10, truncate=False)
    spark.stop()


if __name__ == "__main__":
    main()
