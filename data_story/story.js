const TICKERS = ["NVDA", "TSLA", "SPY"];
const COLORS = { NVDA: "#3b6fb6", TSLA: "#d9822b", SPY: "#8c8c8c" };
const EARLY_DAYS = 12;
const MARGIN = { top: 24, right: 130, bottom: 48, left: 56 };
const WIDTH = 940, HEIGHT = 380;

const fmt = d3.format(".2f");
const shortDate = d => d3.timeFormat("%b %-d")(d3.timeParse("%Y-%m-%d")(d));
const tooltip = d3.select("#tooltip");

function showTooltip(event, html) {
  tooltip.html(html).style("opacity", 1)
    .style("left", `${event.pageX + 12}px`).style("top", `${event.pageY - 12}px`);
}

function hideTooltip() {
  tooltip.style("opacity", 0);
}

// Same rule as review_priority() and review_schedule() in analyze.py, so the slider can show any threshold.
function reviewOutcomes(daily, dates, tau) {
  const pending = new Map();
  const delays = [];
  dates.forEach((date, i) => {
    daily.filter(d => d.Date === date && d.Swing_pct >= tau).forEach(d => {
      if (!pending.has(d.Ticker)) pending.set(d.Ticker, []);
      pending.get(d.Ticker).push({ ...d, pos: i });
    });
    if (pending.size === 0) return;
    const items = [...pending.values()].flat();
    const field = items.some(a => a.Swing_vs_prior_avg === null) ? "Swing_pct" : "Swing_vs_prior_avg";
    const ticker = d3.greatest([...pending.keys()], t => d3.max(pending.get(t), a => a[field]));
    pending.get(ticker).forEach(a => delays.push(i - a.pos));
    pending.delete(ticker);
  });
  const never = d3.sum([...pending.values()], v => v.length);
  return { sameDay: delays.filter(d => d === 0).length, nextDay: delays.filter(d => d === 1).length,
    later: delays.filter(d => d > 1).length, maxDelay: d3.max(delays) ?? 0, never };
}

function drawSwingChart(daily, dates) {
  const svg = d3.select("#swingChart").append("svg").attr("viewBox", [0, 0, WIDTH, HEIGHT]).attr("width", "100%");
  const w = WIDTH - MARGIN.left - MARGIN.right, h = HEIGHT - MARGIN.top - MARGIN.bottom;
  const g = svg.append("g").attr("transform", `translate(${MARGIN.left},${MARGIN.top})`);
  const x = d3.scalePoint(dates, [0, w]).padding(0.5);
  const y = d3.scaleLinear([0, 7], [h, 0]);
  const step = x.step();

  const conflictLayer = g.append("g");
  const earlyLayer = g.append("g");
  g.append("g").attr("class", "axis").attr("transform", `translate(0,${h})`)
    .call(d3.axisBottom(x).tickValues(dates.filter((d, i) => i % 3 === 0)).tickFormat(shortDate));
  g.append("g").attr("class", "axis").call(d3.axisLeft(y).ticks(7).tickFormat(d => `${d}%`));
  g.append("text").attr("class", "axis-label").attr("x", w / 2).attr("y", h + 40).attr("text-anchor", "middle")
    .text("Trading date (America/New_York, 2026)");
  g.append("text").attr("class", "axis-label").attr("transform", "rotate(-90)").attr("x", -h / 2).attr("y", -42)
    .attr("text-anchor", "middle").text("Daily price swing (%)");

  const byTicker = d3.group(daily, d => d.Ticker);
  for (const ticker of TICKERS) {
    const rows = byTicker.get(ticker);
    g.append("path").datum(rows).attr("fill", "none").attr("stroke", COLORS[ticker]).attr("stroke-width", 1.2)
      .attr("stroke-opacity", 0.6).attr("d", d3.line().x(d => x(d.Date)).y(d => y(d.Swing_pct)));
    const last = rows.at(-1);
    g.append("text").attr("class", "series-label").attr("fill", COLORS[ticker])
      .attr("x", x(last.Date) + 10).attr("y", y(last.Swing_pct) + (ticker === "SPY" ? 4 : ticker === "NVDA" ? 10 : -4))
      .text(`${ticker} (avg ${fmt(d3.mean(rows, d => d.Swing_pct))}%)`);
  }

  const dots = g.append("g").selectAll("circle").data(daily).join("circle")
    .attr("cx", d => x(d.Date)).attr("cy", d => y(d.Swing_pct)).attr("stroke", d => COLORS[d.Ticker])
    .on("mousemove", (event, d) => showTooltip(event,
      `<b>${d.Ticker}</b> ${d.Date}<br>Swing ${fmt(d.Swing_pct)}%<br>${d.Swing_vs_prior_avg === null ? "no prior days" : `${fmt(d.Swing_vs_prior_avg)} &times; average of ${d.Prior_days} prior days`}`))
    .on("mouseleave", hideTooltip);

  const thresholdLine = g.append("line").attr("class", "threshold").attr("x1", 0).attr("x2", w);
  const thresholdLabel = g.append("text").attr("class", "threshold-label").attr("x", w + 4);

  function update(tau) {
    const alerts = daily.filter(d => d.Swing_pct >= tau);
    const perDate = d3.rollup(alerts, v => v.map(d => d.Ticker), d => d.Date);
    const conflicts = [...perDate].filter(([, t]) => t.length > 1).map(([date]) => date);
    const early = alerts.filter(d => dates.indexOf(d.Date) < EARLY_DAYS).length;

    dots.attr("r", d => d.Swing_pct >= tau ? 5 : 3)
      .attr("fill", d => d.Swing_pct >= tau ? COLORS[d.Ticker] : "#fff");
    thresholdLine.attr("y1", y(tau)).attr("y2", y(tau));
    thresholdLabel.attr("y", y(tau) + 4).text(`τ = ${tau.toFixed(1)}%`);

    conflictLayer.selectAll("rect").data(conflicts, d => d).join("rect")
      .attr("class", "conflict").attr("x", d => x(d) - step / 2).attr("width", step).attr("y", 0).attr("height", h);

    const earlyEnd = x(dates[EARLY_DAYS - 1]) + step / 2;
    earlyLayer.selectAll("*").remove();
    earlyLayer.append("path").attr("fill", "none").attr("stroke", "#666")
      .attr("d", `M${x(dates[0]) - step / 2},${y(6.6) + 6}V${y(6.6)}H${earlyEnd}V${y(6.6) + 6}`);
    earlyLayer.append("text").attr("class", "annotation").attr("x", (x(dates[0]) + earlyEnd) / 2 - step / 4)
      .attr("y", y(6.6) - 6).attr("text-anchor", "middle")
      .text(`Aug 21 to Sep 8 (first ${EARLY_DAYS} trading days): ${early} of ${alerts.length} alerts`);

    const counts = TICKERS.map(t => `${t} ${alerts.filter(d => d.Ticker === t).length}`).join(", ");
    const review = reviewOutcomes(daily, dates, tau);
    d3.select("#tauValue").text(`${tau.toFixed(1)}%`);
    d3.select("#swingStats").html(`
      <p><strong>At τ = ${tau.toFixed(1)}%:</strong> ${alerts.length} asset alerts (${counts}) on ${perDate.size} distinct dates out of 30.</p>
      <p>Dates with more than one alert: ${conflicts.length ? conflicts.map(d => `${d} (${perDate.get(d).join(" + ")})`).join("; ") : "none"}.</p>
      <p>With one review per day and the relative tie-break: ${review.sameDay} reviewed the same day,
        ${review.nextDay} the next day, ${review.later} later (max delay ${review.maxDelay} trading day${review.maxDelay === 1 ? "" : "s"}), ${review.never} never reviewed.</p>`);
  }

  d3.select("#tau").on("input", event => update(+event.target.value));
  update(3);
}

function drawTables(summary, workload) {
  const table = d3.select("#thresholdTable");
  table.append("caption").text("Alert counts and review outcomes by threshold (all 30 dates)");
  const columns = ["Threshold", "NVDA", "TSLA", "SPY", "Asset alerts", "Distinct dates", "Multi-alert dates",
    "Same day", "Next day", "Later", "Max delay (days)"];
  table.append("thead").append("tr").selectAll("th").data(columns).join("th").text(d => d);
  table.append("tbody").selectAll("tr").data(workload).join("tr")
    .classed("highlight", d => d.Threshold_pct === 3)
    .selectAll("td")
    .data(d => {
      const key = `Alert_days_${d.Threshold_pct}`;
      return [`${d.Threshold_pct.toFixed(0)}%`, ...TICKERS.map(t => summary.find(s => s.Ticker === t)[key]),
        d.Asset_alerts, d.Distinct_alert_dates, d.Multi_asset_dates, d.Reviewed_same_day, d.Reviewed_next_day,
        d.Reviewed_later, d.Max_delay_days];
    })
    .join("td").text(d => d);

  const sTable = d3.select("#summaryTable");
  sTable.append("caption").text("Window summary, August 21 to October 2, 2026");
  const sColumns = ["Ticker", "Dates", "First close (USD)", "Last close (USD)", "Window return (%)",
    "Avg daily swing (%)", "Max swing (%)", "Max swing date"];
  sTable.append("thead").append("tr").selectAll("th").data(sColumns).join("th").text(d => d);
  sTable.append("tbody").selectAll("tr").data(summary).join("tr").selectAll("td")
    .data(d => [d.Ticker, d.N_dates, fmt(d.Close_0), fmt(d.Close_last), fmt(d.Window_return_pct),
      fmt(d.Avg_daily_swing_pct), fmt(d.Max_swing_pct), d.Max_swing_date])
    .join("td").text(d => d);
}

d3.json("output/story_data.json").then(data => {
  const daily = data.daily;
  const dates = [...new Set(daily.map(d => d.Date))].sort();
  drawSwingChart(daily, dates);
  drawTables(data.summary, data.workload);
});
