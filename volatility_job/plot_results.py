"""Draw the three result charts from the Spark outputs."""
import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def plot_volatility(features, path):
    fig, ax = plt.subplots(figsize=(10, 5))
    for ticker, group in features.groupby("Ticker"):
        ax.plot(pd.to_datetime(group["Date"]), group["Vol_20d"] * 100, label=ticker, linewidth=1)
    ax.set_title("20-day rolling volatility (annualized)")
    ax.set_ylabel("Volatility (%)")
    ax.legend(ncol=5, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_anomalies(features, anomalies, path):
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.scatter(pd.to_datetime(features["Date"]), features["Z_Score"], s=6, color="lightgray")
    flagged = anomalies.merge(features[["Ticker", "Date"]], on=["Ticker", "Date"])
    ax.scatter(pd.to_datetime(flagged["Date"]), flagged["Z_Score"], s=22, color="crimson")
    for _, row in flagged.nlargest(8, "Z_Score", keep="all").iterrows():
        ax.annotate(row["Ticker"], (pd.to_datetime(row["Date"]), row["Z_Score"]), fontsize=7)
    ax.axhline(0, color="black", linewidth=0.5)
    ax.set_title("Daily return z-score vs previous 20 days (red = anomaly)")
    ax.set_ylabel("z-score")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_correlation(correlation, path):
    fig, ax = plt.subplots(figsize=(7, 6))
    image = ax.imshow(correlation.values, cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_xticks(range(len(correlation)), correlation.columns, rotation=45)
    ax.set_yticks(range(len(correlation)), correlation.index)
    for i in range(len(correlation)):
        for j in range(len(correlation)):
            ax.text(j, i, f"{correlation.values[i, j]:.2f}", ha="center", va="center", fontsize=7)
    fig.colorbar(image)
    ax.set_title("Daily return correlation")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="output")
    args = parser.parse_args()
    out = Path(args.out_dir)

    features = pd.read_csv(out / "daily_features.csv")
    anomalies = pd.read_csv(out / "anomalies.csv")
    correlation = pd.read_csv(out / "correlation.csv", index_col=0)

    plot_volatility(features, out / "volatility_trend.png")
    plot_anomalies(features, anomalies, out / "anomaly_zscores.png")
    plot_correlation(correlation, out / "correlation_heatmap.png")
    print(f"saved 3 charts to {out}")


if __name__ == "__main__":
    main()
