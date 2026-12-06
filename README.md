# Big Data Analysis of Market Volatility

A PySpark and Airflow pipeline for stock volatility, plus a D3.js data story that uses the results to pick an alert threshold.
Built for EECS E6893 Big Data Analytics at Columbia University, Fall 2026.

## Results

- **Streaming on GCP Dataproc.** A PySpark job pulled AAPL minute bars every 5 minutes for 30 minutes. Each pull was merged with an anti-join, so bars that came back in the next pull were not counted twice. The stream ended with 91 bars and 62 full 30-minute moving averages.
- **Airflow workflow.** A weekday DAG fetches one year of daily prices for 10 stocks, runs the Spark job, draws the charts and logs a summary. The Spark job ranks 20-day annualized volatility with window functions and flags 51 trading days with a return z-score of at least 3.
- **Data story.** One analyst can review one alert per trading day. With a 2% swing threshold, the longest review delay was 5 days. With 4%, every alert was cleared on the same day. A 3% threshold fit the one-review-per-day limit when NVDA and TSLA alerts on the same day were ranked by how unusual each swing was.

![Volatility trend](volatility_job/output/volatility_trend.png)

## Repository layout

| Path | What it does |
|---|---|
| `streaming/streaming_aapl.py` | Simulated stream of AAPL 1-minute bars from the Massive API. Anti-join incremental load and 30-minute moving averages in Spark. |
| `streaming/output/` | The final stream table (91 rows) and moving-average table (62 rows) |
| `volatility_job/fetch_prices.py` | Downloads one year of daily prices for AAPL, MSFT, NVDA, GOOGL, AMZN, META, TSLA, JPM, XOM and SPY with yfinance |
| `volatility_job/analyze_spark.py` | Daily returns, 20-day rolling volatility, z-scores against the previous 20 days, volatility ranking, anomaly days and the return correlation matrix |
| `volatility_job/plot_results.py` | Volatility trend, anomaly z-score and correlation heatmap charts |
| `dags/mini_market_report.py` | Airflow DAG: fetch, Spark analysis, plots, summary log. Runs at 21:30 on weekdays. |
| `dags/watchlist_alert.py` | Airflow DAG: 30-day return and daily swing for NVDA, TSLA and SPY, with a log alert when the latest swing is 3% or more |
| `data_story/` | D3.js page that compares 2%, 3% and 4% swing thresholds for NVDA, TSLA and SPY (Aug 21 to Oct 2, 2026) |
| `docs/img/` | Screenshots of the data story |

## Methods

**Streaming.** Each pull covers the hour before a simulated clock, and the clock moves 5 minutes per pull. The free API tier does not serve current-day bars, so the job replays a completed trading day (`--day`). New rows replace old rows on the key (ticker, timestamp) through a left anti-join followed by a union. The moving average is a 30-minute range window per ticker, and only full windows are kept.

**Volatility and anomalies.** The z-score of a day's return uses the mean and standard deviation of the previous 20 returns only, so it never looks at the day being scored. Rows without a full 20-day history are dropped, because a short window understates the standard deviation and inflates the z-score.

**Alert review rule.** The data story assumes one manual review per trading day. When several assets alert on the same day, the one with the highest swing relative to its own earlier average is reviewed first. The rest wait for the next day. `data_story/analyze.py` computes the review schedule for each threshold, and `story.js` draws it.

## How to run

Python 3.12, Java 17 and Spark 3.5 were used. Install the Python packages:

```
pip install -r requirements.txt
```

Streaming job (needs a Massive API key in the environment):

```
export MASSIVE_API_KEY=...
spark-submit streaming/streaming_aapl.py --day 2026-10-01                     # 30 minutes
spark-submit streaming/streaming_aapl.py --day 2026-10-01 --wait-seconds 15   # quick test
```

Volatility job without Airflow:

```
cd volatility_job
python fetch_prices.py
python analyze_spark.py
python plot_results.py
```

With Airflow 2.10, point `AIRFLOW__CORE__DAGS_FOLDER` at `dags/` and trigger `mini_market_report` or `watchlist_alert`.

Data story:

```
python data_story/fetch_daily.py     # optional: refetch the prices into data_story/data/
python data_story/analyze.py         # writes data_story/output/
python -m http.server 8000           # then open http://localhost:8000/data_story/index.html
```

D3 v7.9.0 is stored in `data_story/lib/`, so the page works offline.

## Data sources

- Massive Stocks API, Custom Bars endpoint, for AAPL minute bars.
- Yahoo Finance through yfinance for daily prices. The saved CSVs are the snapshots behind every number above.
