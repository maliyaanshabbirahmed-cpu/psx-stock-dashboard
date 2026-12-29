"""Network data fetchers for PSX stocks (no UI, no analytics calculations).

Fallback order:
1. Yahoo Finance via yfinance (primary, OHLC)
2. PSX Data Portal EOD endpoint (secondary, no High/Low)
3. Local CSV cache (data/stock_data.csv), filtered by symbol
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf

PKT = ZoneInfo("Asia/Karachi")
REQUEST_TIMEOUT_SECONDS = 10

PSX_STOCKS: dict[str, str] = {
    "OGDC": "Oil & Gas Development Company Limited",
    "HBL": "Habib Bank Limited",
    "MEBL": "Meezan Bank Limited",
    "LUCK": "Lucky Cement Limited",
    "PPL": "Pakistan Petroleum Limited",
    "HUBC": "The Hub Power Company Limited",
    "MARI": "Mari Energies Limited",
}

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}

PSX_EOD_URL = "https://dps.psx.com.pk/timeseries/eod/{symbol}"
PSX_INT_URL = "https://dps.psx.com.pk/timeseries/int/{symbol}"


@dataclass
class FetchResult:
    """Container for a stock data fetch outcome."""

    symbol: str
    df: pd.DataFrame
    source: str  # "yahoo" | "psx_eod" | "cache" | "none"
    source_label: str
    has_ohlc: bool
    freshness_label: str  # "End of day" | "Delayed / latest available" | "Cached" | "Unavailable"
    fetched_at: datetime
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def now_pkt() -> datetime:
    """Return the current timestamp in Asia/Karachi timezone."""
    return datetime.now(tz=PKT)


def fetch_yahoo_history(symbol: str, period: str = "1y") -> tuple[pd.DataFrame, str | None]:
    """Fetch daily OHLCV history from Yahoo Finance using the .KA suffix.

    Uses auto_adjust=False so Close and Adj Close remain separate columns.
    Never uses info or fast_info prices.
    """
    yahoo_symbol = f"{symbol.upper()}.KA"
    try:
        ticker = yf.Ticker(yahoo_symbol)
        raw = ticker.history(period=period, auto_adjust=False)
    except requests.RequestException as exc:
        return pd.DataFrame(), f"Yahoo Finance network error for {yahoo_symbol}: {exc}"
    except (ValueError, KeyError, RuntimeError, OSError) as exc:
        return pd.DataFrame(), f"Yahoo Finance failed for {yahoo_symbol}: {exc}"
    except Exception as exc:  # yfinance can raise provider-specific exceptions
        return pd.DataFrame(), f"Yahoo Finance unexpected error for {yahoo_symbol}: {type(exc).__name__}: {exc}"

    if raw is None or raw.empty:
        return pd.DataFrame(), f"Yahoo Finance returned no rows for {yahoo_symbol}."

    df = raw.copy().reset_index()
    if "Date" not in df.columns:
        # Handle unnamed datetime index
        first_col = df.columns[0]
        df = df.rename(columns={first_col: "Date"})

    for col in ["Open", "High", "Low", "Close", "Adj Close", "Volume"]:
        if col not in df.columns:
            df[col] = np.nan

    df["Symbol"] = symbol.upper()
    df["Source"] = "Yahoo Finance"
    keep_cols = ["Symbol", "Date", "Open", "High", "Low", "Close", "Adj Close", "Volume", "Source"]
    return df[keep_cols], None


def _extract_psx_rows(payload: Any) -> tuple[list[Any] | None, str | None]:
    """Validate the JSON payload shape from PSX Data Portal endpoints."""
    if isinstance(payload, dict):
        if "data" not in payload:
            return None, "PSX response JSON did not include a 'data' field."
        rows = payload["data"]
    elif isinstance(payload, list):
        rows = payload
    else:
        return None, f"PSX response had unexpected type: {type(payload).__name__}."

    if not isinstance(rows, list):
        return None, "PSX response 'data' field is not a list."
    if not rows:
        return None, "PSX response contained zero data rows."
    return rows, None


def fetch_psx_eod(symbol: str) -> tuple[pd.DataFrame, str | None]:
    """Fetch end-of-day data from the unofficial PSX Data Portal endpoint.

    Endpoint returns rows of [unix_ts, close, volume, open].
    High, Low, and Adj Close are unavailable and remain NaN (never estimated).
    """
    sym = symbol.upper()
    url = PSX_EOD_URL.format(symbol=sym)
    try:
        resp = requests.get(url, headers=DEFAULT_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.Timeout:
        return pd.DataFrame(), f"PSX Data Portal timed out after {REQUEST_TIMEOUT_SECONDS}s for {sym}."
    except requests.ConnectionError as exc:
        return pd.DataFrame(), f"Could not connect to PSX Data Portal for {sym}: {exc}"
    except requests.RequestException as exc:
        return pd.DataFrame(), f"PSX Data Portal request failed for {sym}: {exc}"

    if resp.status_code != 200:
        return pd.DataFrame(), f"PSX Data Portal returned HTTP {resp.status_code} for {sym}."

    try:
        payload = resp.json()
    except ValueError as exc:
        return pd.DataFrame(), f"PSX Data Portal returned invalid JSON for {sym}: {exc}"

    rows, shape_err = _extract_psx_rows(payload)
    if shape_err or rows is None:
        return pd.DataFrame(), shape_err or "Unknown PSX EOD response shape."

    parsed: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, (list, tuple)) or len(item) < 4:
            continue
        unix_ts, close_val, volume_val, open_val = item[0], item[1], item[2], item[3]
        try:
            ts = float(unix_ts)
            close_f = float(close_val) if close_val is not None else np.nan
            vol_f = float(volume_val) if volume_val is not None else np.nan
            open_f = float(open_val) if open_val is not None else np.nan
        except (TypeError, ValueError):
            continue
        parsed.append(
            {
                "Symbol": sym,
                "Date": pd.to_datetime(ts, unit="s", utc=True),
                "Open": open_f,
                "High": np.nan,  # PSX EOD endpoint does not provide High
                "Low": np.nan,   # PSX EOD endpoint does not provide Low
                "Close": close_f,
                "Adj Close": np.nan,
                "Volume": vol_f,
                "Source": "PSX Data Portal (EOD)",
            }
        )

    if not parsed:
        return pd.DataFrame(), f"PSX Data Portal EOD payload for {sym} had no valid rows."

    df = pd.DataFrame(parsed).sort_values("Date").reset_index(drop=True)
    return df, None


def fetch_psx_intraday(symbol: str) -> tuple[pd.DataFrame, str | None]:
    """Fetch intraday ticks from the unofficial PSX Data Portal endpoint.

    Endpoint returns rows of [unix_ts, price, volume].
    Used for the 1D line chart only.
    """
    sym = symbol.upper()
    url = PSX_INT_URL.format(symbol=sym)
    try:
        resp = requests.get(url, headers=DEFAULT_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.Timeout:
        return pd.DataFrame(), f"PSX intraday endpoint timed out after {REQUEST_TIMEOUT_SECONDS}s for {sym}."
    except requests.ConnectionError as exc:
        return pd.DataFrame(), f"Could not connect to PSX intraday endpoint for {sym}: {exc}"
    except requests.RequestException as exc:
        return pd.DataFrame(), f"PSX intraday request failed for {sym}: {exc}"

    if resp.status_code != 200:
        return pd.DataFrame(), f"PSX intraday endpoint returned HTTP {resp.status_code} for {sym}."

    try:
        payload = resp.json()
    except ValueError as exc:
        return pd.DataFrame(), f"PSX intraday endpoint returned invalid JSON for {sym}: {exc}"

    rows, shape_err = _extract_psx_rows(payload)
    if shape_err or rows is None:
        return pd.DataFrame(), shape_err or "Unknown PSX intraday response shape."

    parsed: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        unix_ts, price_val, volume_val = item[0], item[1], item[2]
        try:
            ts = float(unix_ts)
            price_f = float(price_val) if price_val is not None else np.nan
            vol_f = float(volume_val) if volume_val is not None else np.nan
        except (TypeError, ValueError):
            continue
        if np.isnan(price_f):
            continue
        parsed.append(
            {
                "Symbol": sym,
                "Timestamp": pd.to_datetime(ts, unit="s", utc=True).tz_convert(PKT),
                "Price": price_f,
                "Volume": vol_f,
            }
        )

    if not parsed:
        return pd.DataFrame(), f"PSX intraday payload for {sym} contained no valid ticks."

    df = pd.DataFrame(parsed).sort_values("Timestamp").reset_index(drop=True)
    return df, None


def load_cached_csv(cache_path: Path, symbol: str) -> tuple[pd.DataFrame, str | None]:
    """Load locally cached stock rows filtered strictly by symbol."""
    sym = symbol.upper()
    if not cache_path.exists():
        return pd.DataFrame(), f"Local cache file not found at {cache_path}."

    try:
        df = pd.read_csv(cache_path)
    except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as exc:
        return pd.DataFrame(), f"Could not read local cache {cache_path}: {exc}"

    if df.empty:
        return pd.DataFrame(), "Local cache file is empty."

    if "Symbol" not in df.columns:
        return pd.DataFrame(), "Local cache file is missing the required 'Symbol' column."

    filtered = df[df["Symbol"].astype(str).str.upper() == sym].copy()
    if filtered.empty:
        return pd.DataFrame(), f"No cached rows found for {sym} in {cache_path}."

    for col in ["Open", "High", "Low", "Close", "Adj Close", "Volume"]:
        if col not in filtered.columns:
            filtered[col] = np.nan

    return filtered, None


def save_cached_csv(cache_path: Path, df: pd.DataFrame, symbol: str) -> str | None:
    """Persist the latest real fetched rows for a symbol into the shared CSV cache.

    Replaces only the given symbol's rows while preserving other symbols.
    """
    if df is None or df.empty:
        return None

    sym = symbol.upper()
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    cols = ["Symbol", "Date", "Open", "High", "Low", "Close", "Adj Close", "Volume", "Source"]
    to_save = df.copy()
    to_save["Symbol"] = sym
    for col in cols:
        if col not in to_save.columns:
            to_save[col] = np.nan
    to_save = to_save[cols]
    # Store ISO date strings cleanly for portability
    to_save["Date"] = pd.to_datetime(to_save["Date"], errors="coerce", utc=True).dt.tz_convert(PKT).dt.strftime(
        "%Y-%m-%d"
    )

    existing = pd.DataFrame(columns=cols)
    if cache_path.exists():
        try:
            read_df = pd.read_csv(cache_path)
            if "Symbol" in read_df.columns:
                existing = read_df[read_df["Symbol"].astype(str).str.upper() != sym].copy()
                for col in cols:
                    if col not in existing.columns:
                        existing[col] = np.nan
                existing = existing[cols]
        except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError, ValueError):
            existing = pd.DataFrame(columns=cols)

    combined = pd.concat([existing, to_save], ignore_index=True)
    try:
        combined.to_csv(cache_path, index=False)
        return None
    except OSError as exc:
        return f"Could not write cache file {cache_path}: {exc}"


def fetch_stock_with_fallback(
    symbol: str,
    cache_path: Path,
    period: str = "1y",
    allow_yahoo: bool = True,
    allow_psx: bool = True,
) -> FetchResult:
    """Fetch stock history using the required fallback order.

    1. Yahoo Finance (yfinance)
    2. PSX Data Portal EOD
    3. Local CSV cache (filtered by symbol)
    """
    sym = symbol.upper()
    fetched_at = now_pkt()
    warnings: list[str] = []

    if allow_yahoo:
        y_df, y_err = fetch_yahoo_history(sym, period=period)
        if not y_df.empty:
            return FetchResult(
                symbol=sym,
                df=y_df,
                source="yahoo",
                source_label=f"Yahoo Finance ({sym}.KA)",
                has_ohlc=True,
                freshness_label="End of day",
                fetched_at=fetched_at,
                warnings=warnings,
            )
        warnings.append(y_err or f"Yahoo Finance unavailable for {sym}.KA.")
    else:
        warnings.append("Yahoo Finance was skipped.")

    if allow_psx:
        p_df, p_err = fetch_psx_eod(sym)
        if not p_df.empty:
            warnings.append(
                "Using PSX Data Portal EOD fallback. This endpoint does not provide "
                "High/Low values, so the candlestick chart and day High/Low are hidden."
            )
            return FetchResult(
                symbol=sym,
                df=p_df,
                source="psx_eod",
                source_label="PSX Data Portal (EOD)",
                has_ohlc=False,
                freshness_label="End of day",
                fetched_at=fetched_at,
                warnings=warnings,
            )
        warnings.append(p_err or f"PSX Data Portal EOD unavailable for {sym}.")
    else:
        warnings.append("PSX Data Portal EOD was skipped.")

    c_df, c_err = load_cached_csv(cache_path, sym)
    if not c_df.empty:
        has_ohlc = c_df[["High", "Low"]].notna().any().any()
        warnings.append(
            "Both online sources failed. Displaying cached data from local CSV."
        )
        return FetchResult(
            symbol=sym,
            df=c_df,
            source="cache",
            source_label="Local Cache (data/stock_data.csv)",
            has_ohlc=bool(has_ohlc),
            freshness_label="Cached",
            fetched_at=fetched_at,
            warnings=warnings,
        )
    warnings.append(c_err or f"No cached data available for {sym}.")

    return FetchResult(
        symbol=sym,
        df=pd.DataFrame(),
        source="none",
        source_label="Unavailable",
        has_ohlc=False,
        freshness_label="Unavailable",
        fetched_at=fetched_at,
        warnings=warnings,
        error=" | ".join(warnings),
    )
