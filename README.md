# PSX Finance — Market Terminal Dashboard

A Streamlit finance terminal for Pakistan Stock Exchange (PSX) stocks built with **real market data only**. No prices are invented, simulated, or forward-filled.

## Data Sources

1. **[`umairsandhu/psx-dps`](https://github.com/umairsandhu/psx-dps)** — unofficial zero-dependency client for the official PSX Data Portal (`dps.psx.com.pk`) with built-in node failover, market-aware caching, and rate limiting. Used for:
   - Live quotes, market indices (`KSE-100`, `KSE-30`, `ALLSHR`), and market breadth
   - Secondary EOD history fallback (omits High/Low; never estimated)
   - Intraday ticks for the `1D` chart
2. **Yahoo Finance (`yfinance`)** — primary daily historical OHLCV + Adjusted Close source using `.KA` suffixes (`auto_adjust=False`).
3. **Local CSV cache (`data/stock_data.csv`)** — last successful real fetch, strictly filtered by symbol, with a clear cached-data warning.

## Features

- **PSX Finance Market Terminal UI** — obsidian dark & emerald theme with left workspace navigation (`Dashboard`, `Active Stocks`, `Market Overview`, `Watchlist`, `Stock Analysis`).
- **Live Ticker Strip & KPI Row** — Current price, previous close, daily change, change %, day high, day low (in PKR).
- **Interactive Plotly Charts** — emerald Close line with SMA 20 (sky blue) & SMA 50 (amber) + zoom range slider, OHLC candlesticks, trading volume bars, Market Performance (`% change` comparison across real tracked stocks), and Market Strength gauge.
- **Watchlist & Market Movers** — interactive starred watchlist, Top Gainers, Top Losers, Active Stocks table, and Historical OHLCV table with CSV export.
- **Smart Caching & Auto-Refresh** — `st.cache_data(ttl=...)` and non-blocking `st.fragment(run_every=...)`.

## Install and Run

```bash
cd psx_stock_dashboard
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Deploy on Streamlit Community Cloud

- **Repository:** `maliyaanshabbirahmed-cpu/psx-stock-dashboard`
- **Branch:** `main`
- **Main file path:** `app.py`
- **Python version (Advanced settings):** `3.12`

## Data Source Disclaimer

Neither Yahoo Finance nor the unofficial PSX Data Portal endpoints read by `psx-dps` are guaranteed or licensed real-time feeds, and either can change or become unavailable without notice. Always check PSX's terms of use before public or commercial use.
