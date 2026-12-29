"""Data cleaning, moving averages, period filtering, and metric calculations.

Pure Pandas/NumPy logic: no network calls, no Streamlit UI.
"""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

PKT = ZoneInfo("Asia/Karachi")

PERIOD_DAYS: dict[str, int] = {
    "1W": 7,
    "1M": 30,
    "3M": 90,
    "6M": 180,
    "1Y": 365,
}


def clean_history(df: pd.DataFrame) -> pd.DataFrame:
    """Clean raw stock history according to PSX dashboard rules.

    - Parse dates and convert to Asia/Karachi
    - Coerce numeric columns without inventing or forward-filling values
    - Drop rows with missing Close
    - Remove flat holiday rows (O=H=L=C with zero/missing volume)
    - Sort ascending and remove duplicate dates (keep last)
    - Compute SMA_20 and SMA_50 on the full history BEFORE period filtering
    """
    if df is None or df.empty:
        return pd.DataFrame()

    out = df.copy()

    # Parse timestamps safely and convert to Asia/Karachi
    parsed_dates = pd.to_datetime(out["Date"], errors="coerce", utc=True)
    out = out.loc[parsed_dates.notna()].copy()
    parsed_dates = parsed_dates.loc[parsed_dates.notna()].dt.tz_convert(PKT)
    out["Date"] = parsed_dates.dt.normalize()

    for col in ["Open", "High", "Low", "Close", "Adj Close", "Volume"]:
        if col not in out.columns:
            out[col] = np.nan
        out[col] = pd.to_numeric(out[col], errors="coerce")

    # Drop rows with missing Close (latest row can arrive with volume but no prices)
    out = out.dropna(subset=["Close"])

    if out.empty:
        return out

    # Remove holiday rows appearing as flat bars (O=H=L=C) with no volume
    has_all_ohlc = out[["Open", "High", "Low", "Close"]].notna().all(axis=1)
    is_flat = (
        has_all_ohlc
        & np.isclose(out["Open"], out["High"], equal_nan=False)
        & np.isclose(out["High"], out["Low"], equal_nan=False)
        & np.isclose(out["Low"], out["Close"], equal_nan=False)
    )
    no_volume = out["Volume"].isna() | (out["Volume"] <= 0)
    out = out.loc[~(is_flat & no_volume)].copy()

    # Sort ascending and deduplicate dates
    out = out.sort_values("Date").drop_duplicates(subset=["Date"], keep="last").reset_index(drop=True)

    # Compute indicators on the full cleaned history (do not forward-fill prices)
    out["SMA_20"] = out["Close"].rolling(window=20, min_periods=20).mean()
    out["SMA_50"] = out["Close"].rolling(window=50, min_periods=50).mean()

    # Daily change against previous valid trading row
    prev_close = out["Close"].shift(1)
    valid_prev = prev_close.notna() & (prev_close != 0)
    out["Change"] = np.where(valid_prev, out["Close"] - prev_close, np.nan)
    out["Change_Pct"] = np.where(valid_prev, (out["Close"] - prev_close) / prev_close * 100.0, np.nan)

    return out


def filter_by_period(df: pd.DataFrame, period: str) -> pd.DataFrame:
    """Filter an already-cleaned, indicator-enriched DataFrame by period."""
    if df is None or df.empty:
        return pd.DataFrame()

    period_key = period.upper()
    if period_key not in PERIOD_DAYS:
        return df.copy()

    max_date = df["Date"].max()
    cutoff = max_date - pd.Timedelta(days=PERIOD_DAYS[period_key])
    filtered = df.loc[df["Date"] >= cutoff].copy().reset_index(drop=True)
    return filtered


def compute_summary_metrics(df: pd.DataFrame) -> dict[str, Any]:
    """Compute top-level KPI values from the last two valid history rows."""
    empty_metrics: dict[str, Any] = {
        "current_price": None,
        "previous_close": None,
        "change": None,
        "change_pct": None,
        "day_high": None,
        "day_low": None,
        "volume": None,
        "latest_date": None,
    }
    if df is None or df.empty:
        return empty_metrics

    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) >= 2 else None

    def _to_float(val: Any) -> float | None:
        if val is None or pd.isna(val):
            return None
        f = float(val)
        return f if np.isfinite(f) else None

    current_price = _to_float(latest.get("Close"))
    previous_close = _to_float(prev.get("Close")) if prev is not None else None

    change: float | None = None
    change_pct: float | None = None
    if current_price is not None and previous_close is not None and previous_close != 0:
        change = current_price - previous_close
        change_pct = (change / previous_close) * 100.0

    latest_date = latest.get("Date")
    latest_date_str = (
        latest_date.strftime("%Y-%m-%d") if hasattr(latest_date, "strftime") and pd.notna(latest_date) else None
    )

    return {
        "current_price": current_price,
        "previous_close": previous_close,
        "change": change,
        "change_pct": change_pct,
        "day_high": _to_float(latest.get("High")),
        "day_low": _to_float(latest.get("Low")),
        "volume": _to_float(latest.get("Volume")),
        "latest_date": latest_date_str,
    }


def prepare_table_df(df: pd.DataFrame) -> pd.DataFrame:
    """Format the filtered history DataFrame for display and CSV download."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["Date", "Open", "High", "Low", "Close", "Adjusted Close", "Volume"])

    table = pd.DataFrame(
        {
            "Date": df["Date"].dt.strftime("%Y-%m-%d"),
            "Open": df["Open"],
            "High": df["High"],
            "Low": df["Low"],
            "Close": df["Close"],
            "Adjusted Close": df["Adj Close"],
            "Volume": df["Volume"],
        }
    )
    # Show newest rows first in the table
    return table.sort_values("Date", ascending=False).reset_index(drop=True)
