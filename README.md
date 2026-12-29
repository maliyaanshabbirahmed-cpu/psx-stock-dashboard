# Pakistan Stock Exchange (PSX) Stock Dashboard

A Streamlit finance dashboard for tracking Pakistan Stock Exchange (PSX) stocks using real market data only. No prices are invented, simulated, or forward-filled.

## Features

- **Real data with clear fallback order:**
  1. **Yahoo Finance (`yfinance`)** — primary source using `.KA` suffixes (`auto_adjust=False` so `Close` and `Adj Close` stay separate).
  2. **PSX Data Portal (`dps.psx.com.pk`)** — secondary unofficial public EOD endpoint (omits High/Low, so candlestick and Day High/Low are hidden rather than estimated) and intraday ticks for the `1D` chart.
  3. **Local CSV cache (`data/stock_data.csv`)** — last successful real fetch, strictly filtered by symbol, with a clear cached-data warning.
- **Data cleaning & indicators (Pandas):** Converts timestamps to `Asia/Karachi`, drops rows with missing `Close`, removes flat holiday rows (`O=H=L=C` with zero/missing volume), deduplicates dates, and calculates `SMA 20` and `SMA 50` on full history before period filtering.
- **Interactive Plotly dark theme charts:** Close line with SMA 20 & SMA 50, OHLC candlestick, trading volume bars, weekend gap removal via `rangebreaks`, hover tooltips, and zoom.
- **CSV export:** Download the filtered rows displayed in the data table.
- **Caching & non-blocking auto-refresh:** Uses `st.cache_data(ttl=...)` and `st.fragment(run_every=...)`.

## Supported Symbols

| Symbol | Company | Yahoo Ticker |
| --- | --- | --- |
| `OGDC` | Oil & Gas Development Company Limited | `OGDC.KA` |
| `HBL` | Habib Bank Limited | `HBL.KA` |
| `MEBL` | Meezan Bank Limited | `MEBL.KA` |
| `LUCK` | Lucky Cement Limited | `LUCK.KA` |
| `PPL` | Pakistan Petroleum Limited | `PPL.KA` |
| `HUBC` | The Hub Power Company Limited | `HUBC.KA` |
| `MARI` | Mari Energies Limited | `MARI.KA` |

## Project Structure

```
psx_stock_dashboard/
├── app.py                 # layout, sidebar, caching, auto-refresh only
├── requirements.txt       # minimum tested versions
├── README.md
├── data/stock_data.csv    # last successful real fetch, written by the app
├── utils/
│   ├── __init__.py
│   ├── data_fetcher.py    # network calls and CSV cache I/O only
│   ├── data_processor.py  # cleaning, SMA calculations, metrics (pure Pandas)
│   └── charts.py          # Plotly dark-theme Figure builders
└── assets/style.css       # dark navy theme
```

## Install and Run

```bash
cd psx_stock_dashboard
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

On Windows (PowerShell):

```powershell
cd psx_stock_dashboard
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

## Data Source Disclaimer

Neither Yahoo Finance nor the unofficial PSX Data Portal endpoints (`https://dps.psx.com.pk/timeseries/eod/{SYMBOL}` and `/int/{SYMBOL}`) are guaranteed or licensed real-time feeds, and either can change or become unavailable without notice. Always check PSX's terms of use before public or commercial use.
