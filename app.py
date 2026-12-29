"""Pakistan Stock Exchange (PSX) Dashboard built with Streamlit, Pandas, and Plotly.

Layout, sidebar, caching, and auto-refresh orchestration only.
Data fetching lives in utils/data_fetcher.py.
Data cleaning & calculations live in utils/data_processor.py.
Plotly figures live in utils/charts.py.
"""

from __future__ import annotations

from datetime import timedelta
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

from utils.charts import (
    build_candlestick_chart,
    build_close_sma_chart,
    build_intraday_chart,
    build_volume_chart,
)
from utils.data_fetcher import (
    PSX_STOCKS,
    FetchResult,
    fetch_psx_intraday,
    fetch_stock_with_fallback,
    now_pkt,
    save_cached_csv,
)
from utils.data_processor import (
    clean_history,
    compute_summary_metrics,
    filter_by_period,
    prepare_table_df,
)

BASE_DIR = Path(__file__).resolve().parent
CACHE_PATH = BASE_DIR / "data" / "stock_data.csv"
CSS_PATH = BASE_DIR / "assets" / "style.css"

PERIOD_OPTIONS = ["1D", "1W", "1M", "3M", "6M", "1Y"]
REFRESH_OPTIONS: dict[str, timedelta | None] = {
    "Off": None,
    "1 min": timedelta(minutes=1),
    "5 min": timedelta(minutes=5),
    "15 min": timedelta(minutes=15),
}

st.set_page_config(
    page_title="Pakistan Stock Market Live Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _load_css() -> None:
    if CSS_PATH.exists():
        css = CSS_PATH.read_text(encoding="utf-8")
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


@st.cache_data(ttl=300, show_spinner=False)
def _cached_fetch_history(symbol: str, period: str = "1y") -> FetchResult:
    result = fetch_stock_with_fallback(symbol=symbol, cache_path=CACHE_PATH, period=period)
    if result.source in {"yahoo", "psx_eod"} and not result.df.empty:
        save_err = save_cached_csv(CACHE_PATH, result.df, symbol)
        if save_err:
            result.warnings.append(save_err)
    return result


@st.cache_data(ttl=60, show_spinner=False)
def _cached_fetch_intraday(symbol: str) -> tuple[pd.DataFrame, str | None, str]:
    df, err = fetch_psx_intraday(symbol)
    fetched_str = now_pkt().strftime("%Y-%m-%d %H:%M:%S PKT")
    return df, err, fetched_str


def _fmt_pkr(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    return f"PKR {value:,.2f}"


def _fmt_signed(value: float | None, suffix: str = "", prefix: str = "") -> str:
    if value is None or pd.isna(value):
        return "N/A"
    sign = "+" if value > 0 else ""
    return f"{sign}{prefix}{value:,.2f}{suffix}"


def _fmt_volume(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    return f"{value:,.0f}"


def _direction_class(value: float | None) -> str:
    if value is None or pd.isna(value) or value == 0:
        return "neutral"
    return "gain" if value > 0 else "loss"


def _badge_class(freshness_label: str) -> str:
    label_low = freshness_label.lower()
    if "cached" in label_low:
        return "psx-badge-cached"
    if "delayed" in label_low:
        return "psx-badge-delayed"
    return "psx-badge-eod"


def _metric_card_html(label: str, value: str, value_class: str = "", sub: str = "") -> str:
    cls = f"metric-value {value_class}".strip()
    sub_html = f'<div class="metric-sub">{escape(sub)}</div>' if sub else ""
    return (
        '<div class="metric-card">'
        f'<div class="metric-label">{escape(label)}</div>'
        f'<div class="{cls}">{escape(value)}</div>'
        f"{sub_html}"
        "</div>"
    )


def _render_dashboard(symbol: str, company_name: str, selected_period: str) -> None:
    with st.spinner(f"Fetching market data for {symbol}..."):
        fetch_result = _cached_fetch_history(symbol, period="1y")

    if fetch_result.df.empty:
        st.error(
            f"Unable to load real market data for {symbol} ({company_name}). "
            "No fallback data is available."
        )
        if fetch_result.error:
            with st.expander("Technical error details"):
                st.write(fetch_result.error)
        st.stop()

    cleaned_full = clean_history(fetch_result.df)
    if cleaned_full.empty:
        st.error(
            f"Fetched data for {symbol} contained no valid rows after removing "
            "missing closes and flat holiday rows."
        )
        st.stop()

    metrics = compute_summary_metrics(cleaned_full)
    newest_date_str = metrics["latest_date"] or "N/A"
    fetched_time_str = fetch_result.fetched_at.strftime("%Y-%m-%d %H:%M:%S PKT")

    badge_cls = _badge_class(fetch_result.freshness_label)
    header_html = (
        '<div class="psx-header">'
        '<div class="psx-title">Pakistan Stock Market Live Dashboard</div>'
        f'<div class="psx-subtitle">{escape(company_name)} ({escape(symbol)})</div>'
        '<div class="psx-freshness">'
        f'<span class="psx-badge {badge_cls}">{escape(fetch_result.freshness_label)}</span>'
        f'<span><strong>Source:</strong> {escape(fetch_result.source_label)}</span>'
        f'<span><strong>Newest Data:</strong> {escape(newest_date_str)} (Asia/Karachi)</span>'
        f'<span><strong>Fetched:</strong> {escape(fetched_time_str)}</span>'
        "</div>"
        "</div>"
    )
    st.markdown(header_html, unsafe_allow_html=True)

    if fetch_result.source == "cache":
        st.warning(f"Showing cached data from {newest_date_str} because live sources could not be reached.")
    elif fetch_result.source == "psx_eod":
        st.info(
            "Using PSX Data Portal (EOD) fallback. This endpoint does not include High/Low prices, "
            "so the candlestick chart and Day High/Low are hidden."
        )

    for warn_msg in fetch_result.warnings:
        # Avoid repeating the same fallback summary banner
        if fetch_result.source == "psx_eod" and "does not provide High/Low" in warn_msg:
            continue
        if fetch_result.source == "cache" and "Displaying cached data" in warn_msg:
            continue
        st.caption(f"Note: {warn_msg}")

    # KPI Metric Cards
    chg_cls = _direction_class(metrics["change"])
    chg_pct_cls = _direction_class(metrics["change_pct"])

    row1 = st.columns(4)
    with row1[0]:
        st.markdown(
            _metric_card_html(
                "Current Price",
                _fmt_pkr(metrics["current_price"]),
                sub=f"As of {newest_date_str}",
            ),
            unsafe_allow_html=True,
        )
    with row1[1]:
        st.markdown(
            _metric_card_html("Previous Close", _fmt_pkr(metrics["previous_close"])),
            unsafe_allow_html=True,
        )
    with row1[2]:
        st.markdown(
            _metric_card_html(
                "Change",
                _fmt_signed(metrics["change"], prefix="PKR "),
                value_class=chg_cls,
            ),
            unsafe_allow_html=True,
        )
    with row1[3]:
        st.markdown(
            _metric_card_html(
                "Change %",
                _fmt_signed(metrics["change_pct"], suffix="%"),
                value_class=chg_pct_cls,
            ),
            unsafe_allow_html=True,
        )

    if fetch_result.has_ohlc:
        row2 = st.columns(3)
        with row2[0]:
            st.markdown(_metric_card_html("Day High", _fmt_pkr(metrics["day_high"])), unsafe_allow_html=True)
        with row2[1]:
            st.markdown(_metric_card_html("Day Low", _fmt_pkr(metrics["day_low"])), unsafe_allow_html=True)
        with row2[2]:
            st.markdown(_metric_card_html("Volume", _fmt_volume(metrics["volume"])), unsafe_allow_html=True)
    else:
        row2 = st.columns([1, 2])
        with row2[0]:
            st.markdown(_metric_card_html("Volume", _fmt_volume(metrics["volume"])), unsafe_allow_html=True)
        with row2[1]:
            st.markdown(
                _metric_card_html(
                    "Day High / Low",
                    "Unavailable",
                    value_class="neutral",
                    sub="PSX EOD endpoint omits High and Low values; values are never estimated.",
                ),
                unsafe_allow_html=True,
            )

    # Charts
    if selected_period == "1D":
        st.markdown('<div class="section-heading">Intraday Chart (1 Day)</div>', unsafe_allow_html=True)
        with st.spinner(f"Fetching intraday ticks for {symbol}..."):
            intraday_df, intra_err, intra_fetched = _cached_fetch_intraday(symbol)
        if intraday_df.empty:
            st.warning(
                f"Intraday (1D) data is unavailable for {symbol}. "
                "A single daily bar is not a 1D chart, so no intraday chart is plotted."
            )
            if intra_err:
                st.caption(f"Details: {intra_err} (checked {intra_fetched})")
        else:
            latest_tick_str = intraday_df["Timestamp"].max().strftime("%Y-%m-%d %H:%M:%S PKT")
            st.caption(
                f"Intraday source: PSX Data Portal (Delayed / latest available) • "
                f"Newest tick: {latest_tick_str} • Fetched: {intra_fetched}"
            )
            st.plotly_chart(
                build_intraday_chart(intraday_df, symbol),
                width="stretch",
                theme=None,
                config={"displayModeBar": True},
            )
        filtered_df = cleaned_full.tail(1).copy()
    else:
        filtered_df = filter_by_period(cleaned_full, selected_period)
        if filtered_df.empty:
            st.warning(f"No trading rows available in the selected {selected_period} range.")
        else:
            st.plotly_chart(
                build_close_sma_chart(filtered_df, symbol),
                width="stretch",
                theme=None,
                config={"displayModeBar": True},
            )

            if fetch_result.has_ohlc:
                st.plotly_chart(
                    build_candlestick_chart(filtered_df, symbol),
                    width="stretch",
                    theme=None,
                    config={"displayModeBar": True},
                )
            else:
                st.info(
                    "Candlestick chart hidden because the active data source does not supply "
                    "real High and Low prices."
                )

            st.plotly_chart(
                build_volume_chart(filtered_df, symbol),
                width="stretch",
                theme=None,
                config={"displayModeBar": True},
            )

    # Data table + CSV export
    st.markdown('<div class="section-heading">Historical Data Table</div>', unsafe_allow_html=True)
    table_df = prepare_table_df(filtered_df)
    st.dataframe(
        table_df,
        width="stretch",
        hide_index=True,
        column_config={
            "Open": st.column_config.NumberColumn("Open (PKR)", format="%.2f"),
            "High": st.column_config.NumberColumn("High (PKR)", format="%.2f"),
            "Low": st.column_config.NumberColumn("Low (PKR)", format="%.2f"),
            "Close": st.column_config.NumberColumn("Close (PKR)", format="%.2f"),
            "Adjusted Close": st.column_config.NumberColumn("Adjusted Close (PKR)", format="%.2f"),
            "Volume": st.column_config.NumberColumn("Volume", format="%d"),
        },
    )

    csv_bytes = table_df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label=f"Download {symbol} ({selected_period}) CSV",
        data=csv_bytes,
        file_name=f"{symbol}_{selected_period}_psx_data.csv",
        mime="text/csv",
        width="content",
    )


def main() -> None:
    _load_css()

    with st.sidebar:
        st.markdown("### Dashboard Controls")
        symbol_labels = {sym: f"{sym} — {name}" for sym, name in PSX_STOCKS.items()}
        selected_symbol = st.selectbox(
            "Select PSX Stock",
            options=list(PSX_STOCKS.keys()),
            format_func=lambda sym: symbol_labels[sym],
            index=0,
        )
        selected_period = st.radio(
            "Time Period",
            options=PERIOD_OPTIONS,
            index=5,  # Default 1Y
            horizontal=True,
        )
        refresh_label = st.selectbox(
            "Auto-Refresh Interval",
            options=list(REFRESH_OPTIONS.keys()),
            index=0,
        )
        refresh_every = REFRESH_OPTIONS[refresh_label]

        if st.button("Refresh Data", width="stretch"):
            st.cache_data.clear()
            st.rerun()

        st.markdown("---")
        st.caption(
            "Data comes from Yahoo Finance (`.KA`) and PSX Data Portal public endpoints. "
            "No prices are invented or forward-filled."
        )

    company_name = PSX_STOCKS[selected_symbol]

    if refresh_every is not None:
        @st.fragment(run_every=refresh_every)
        def _auto_refresh_panel() -> None:
            _render_dashboard(selected_symbol, company_name, selected_period)

        _auto_refresh_panel()
    else:
        _render_dashboard(selected_symbol, company_name, selected_period)


if __name__ == "__main__":
    main()
