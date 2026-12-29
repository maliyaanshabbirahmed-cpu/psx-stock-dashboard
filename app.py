"""PSX Finance — Market Terminal Dashboard (Streamlit, Pandas, Plotly).

Integrates:
- Yahoo Finance (yfinance .KA) for daily OHLC + Adj Close history
- umairsandhu/psx-dps for official PSX Data Portal live market watch, indices,
  breadth, node-failover EOD fallback, and intraday ticks
- Local CSV cache (data/stock_data.csv) strictly filtered by symbol

Never invents, simulates, or forward-fills market prices.
"""

from __future__ import annotations

from datetime import timedelta
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from utils.charts import (
    build_candlestick_chart,
    build_close_sma_chart,
    build_intraday_chart,
    build_market_performance_chart,
    build_market_strength_gauge,
    build_volume_chart,
)
from utils.data_fetcher import (
    HAS_PSX_DPS,
    PSX_SECTORS,
    PSX_STOCKS,
    FetchResult,
    LiveMarketSnapshot,
    fetch_psx_dps_market_overview,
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

NAV_OPTIONS = [
    "Dashboard",
    "Active Stocks",
    "Market Overview",
    "Watchlist",
    "Stock Analysis",
]

PERIOD_OPTIONS = ["1D", "1W", "1M", "3M", "6M", "1Y"]
REFRESH_OPTIONS: dict[str, timedelta | None] = {
    "Off": None,
    "1 min": timedelta(minutes=1),
    "5 min": timedelta(minutes=5),
    "15 min": timedelta(minutes=15),
}

st.set_page_config(
    page_title="PSX Finance — Market Terminal",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _load_css() -> None:
    if CSS_PATH.exists():
        st.markdown(f"<style>{CSS_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def _init_session_state() -> None:
    if "watchlist" not in st.session_state:
        st.session_state.watchlist = ["OGDC", "MEBL", "MARI"]
    if "selected_symbol" not in st.session_state:
        st.session_state.selected_symbol = "OGDC"
    if "selected_period" not in st.session_state:
        st.session_state.selected_period = "1Y"


@st.cache_data(ttl=300, show_spinner=False)
def _cached_fetch_history(symbol: str, period: str = "1y") -> FetchResult:
    result = fetch_stock_with_fallback(symbol=symbol, cache_path=CACHE_PATH, period=period)
    if result.source in {"yahoo", "psx_eod"} and not result.df.empty:
        save_err = save_cached_csv(CACHE_PATH, result.df, symbol)
        if save_err:
            result.warnings.append(save_err)
    return result


@st.cache_data(ttl=300, show_spinner=False)
def _cached_fetch_all_histories(period: str = "1y") -> dict[str, FetchResult]:
    out: dict[str, FetchResult] = {}
    for sym in PSX_STOCKS:
        res = _cached_fetch_history(sym, period=period)
        out[sym] = res
    return out


@st.cache_data(ttl=60, show_spinner=False)
def _cached_psx_overview() -> LiveMarketSnapshot:
    return fetch_psx_dps_market_overview(timeout=6.0)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_fetch_intraday(symbol: str) -> tuple[pd.DataFrame, str | None, str]:
    df, err = fetch_psx_intraday(symbol)
    return df, err, now_pkt().strftime("%Y-%m-%d %H:%M:%S PKT")


def _fmt_num(val: float | None, decimals: int = 2) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{val:,.{decimals}f}"


def _fmt_signed(val: float | None, suffix: str = "") -> str:
    if val is None or pd.isna(val):
        return "N/A"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:,.2f}{suffix}"


def _fmt_compact_vol(val: float | None) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    v = float(val)
    if v >= 1_000_000_000:
        return f"{v / 1_000_000_000:.2f}B"
    if v >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if v >= 1_000:
        return f"{v / 1_000:.1f}K"
    return f"{v:,.0f}"


def _dir_cls(val: float | None) -> str:
    if val is None or pd.isna(val) or val == 0:
        return "neutral"
    return "gain" if val > 0 else "loss"


def _fresh_pill_cls(label: str) -> str:
    low = label.lower()
    if "cached" in low:
        return "cached"
    if "delayed" in low:
        return "delayed"
    return "eod"


def _build_stock_summaries(
    all_histories: dict[str, FetchResult],
    psx_snap: LiveMarketSnapshot,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for sym, name in PSX_STOCKS.items():
        live_q = psx_snap.quotes.get(sym)
        hist_res = all_histories.get(sym)
        cleaned = clean_history(hist_res.df) if hist_res and not hist_res.df.empty else pd.DataFrame()
        m = compute_summary_metrics(cleaned)

        price = live_q.get("close") if live_q and live_q.get("close") is not None else m["current_price"]
        prev = live_q.get("ldcp") if live_q and live_q.get("ldcp") is not None else m["previous_close"]
        chg = live_q.get("change") if live_q and live_q.get("change") is not None else m["change"]
        pct = live_q.get("percentChange") if live_q and live_q.get("percentChange") is not None else m["change_pct"]
        vol = live_q.get("volume") if live_q and live_q.get("volume") is not None else m["volume"]

        rows.append(
            {
                "symbol": sym,
                "name": name,
                "sector": PSX_SECTORS.get(sym, "Equities"),
                "price": price,
                "prev_close": prev,
                "change": chg,
                "change_pct": pct,
                "volume": vol,
                "source": "psx-dps" if live_q else (hist_res.source if hist_res else "none"),
                "available": price is not None and not pd.isna(price),
            }
        )
    return rows


def _render_ticker_strip(psx_snap: LiveMarketSnapshot, summaries: list[dict[str, Any]]) -> None:
    items_html: list[str] = []
    if psx_snap.indices:
        for idx in psx_snap.indices[:4]:
            name = str(idx.get("index") or idx.get("INDEX") or idx.get("name") or "")
            val = idx.get("current") or idx.get("CURRENT") or ""
            pct = idx.get("changePercent") or idx.get("CHANGE (%)") or idx.get("change") or ""
            if not name:
                continue
            pct_str = str(pct)
            cls = "gain" if pct_str.startswith("+") or (pct_str and not pct_str.startswith("-") and pct_str != "0") else ("loss" if pct_str.startswith("-") else "neutral")
            items_html.append(
                f'<span class="ticker-item"><span class="ticker-sym">{escape(name)}</span>'
                f'<span class="ticker-val">{escape(str(val))}</span>'
                f'<span class="ticker-chg {cls}">{escape(pct_str)}</span></span>'
            )
    else:
        for row in summaries:
            if not row["available"]:
                continue
            cls = _dir_cls(row["change_pct"])
            items_html.append(
                f'<span class="ticker-item"><span class="ticker-sym">{escape(row["symbol"])}</span>'
                f'<span class="ticker-val">{_fmt_num(row["price"])}</span>'
                f'<span class="ticker-chg {cls}">{_fmt_signed(row["change_pct"], "%")}</span></span>'
            )

    if items_html:
        st.markdown(f'<div class="ticker-strip">{"".join(items_html)}</div>', unsafe_allow_html=True)


def _render_kpi_cards(
    symbol: str,
    metrics: dict[str, Any],
    has_ohlc: bool,
    latest_date: str,
) -> None:
    chg_cls = _dir_cls(metrics["change"])
    pct_cls = _dir_cls(metrics["change_pct"])
    arrow_chg = "↗" if chg_cls == "gain" else ("↘" if chg_cls == "loss" else "•")

    cards = [
        ("Current price", _fmt_num(metrics["current_price"]), "PKR", "", symbol, "$", ""),
        ("Previous close", _fmt_num(metrics["previous_close"]), "PKR", "", "Previous session", "↺", ""),
        ("Daily change", _fmt_signed(metrics["change"]), "PKR", chg_cls, "Since previous close", arrow_chg, chg_cls),
        ("Percentage change", _fmt_signed(metrics["change_pct"], "%"), "", pct_cls, "Daily performance", "%", pct_cls),
        (
            "Day high",
            _fmt_num(metrics["day_high"]) if has_ohlc else "N/A",
            "PKR" if has_ohlc else "",
            "" if has_ohlc else "neutral",
            "Session high" if has_ohlc else "Omitted by source",
            "↗",
            "",
        ),
        (
            "Day low",
            _fmt_num(metrics["day_low"]) if has_ohlc else "N/A",
            "PKR" if has_ohlc else "",
            "" if has_ohlc else "neutral",
            f"As of {latest_date}" if has_ohlc else "Omitted by source",
            "↘",
            "",
        ),
    ]

    cols = st.columns(6)
    for col, (label, val, unit, val_cls, sub, icon, icon_cls) in zip(cols, cards):
        unit_html = f'<span class="unit">{escape(unit)}</span>' if unit else ""
        html = (
            '<div class="kpi-card">'
            '<div class="kpi-top">'
            f'<span class="kpi-label">{escape(label)}</span>'
            f'<span class="kpi-icon {icon_cls}">{escape(icon)}</span>'
            '</div>'
            f'<div class="kpi-val {val_cls}">{escape(val)}{unit_html}</div>'
            f'<div class="kpi-sub">{escape(sub)}</div>'
            '</div>'
        )
        with col:
            st.markdown(html, unsafe_allow_html=True)


def _render_mover_card(title: str, tag: str, tag_cls: str, rows: list[dict[str, Any]], empty_msg: str) -> None:
    if not rows:
        body = f'<div class="mover-name" style="padding:0.75rem 0;">{escape(empty_msg)}</div>'
    else:
        row_html: list[str] = []
        for r in rows:
            cls = _dir_cls(r["change_pct"])
            arrow = "↗ " if cls == "gain" else ("↘ " if cls == "loss" else "")
            row_html.append(
                '<div class="mover-row">'
                '<div>'
                f'<div class="mover-sym">{escape(r["symbol"])}</div>'
                f'<div class="mover-name">{escape(r["name"])}</div>'
                '</div>'
                '<div class="mover-right">'
                f'<div class="mover-price">{_fmt_num(r["price"])}</div>'
                f'<div class="mover-pct {cls}">{arrow}{_fmt_signed(r["change_pct"], "%")}</div>'
                '</div>'
                '</div>'
            )
        body = "".join(row_html)

    st.markdown(
        '<div class="term-card">'
        '<div class="term-card-head">'
        f'<span class="term-card-title">{escape(title)}</span>'
        f'<span class="term-card-tag {tag_cls}">{escape(tag)}</span>'
        '</div>'
        f'{body}'
        '</div>',
        unsafe_allow_html=True,
    )


def _render_market_overview_section(
    all_histories: dict[str, FetchResult],
    psx_snap: LiveMarketSnapshot,
    summaries: list[dict[str, Any]],
    selected_period: str,
) -> None:
    st.markdown(
        '<div class="sec-eyebrow">MARKET OVERVIEW</div>'
        '<div class="sec-title">The broader market</div>'
        '<div class="sec-sub">Normalized movement and breadth across real available PSX data</div>',
        unsafe_allow_html=True,
    )

    series_map: dict[str, pd.DataFrame] = {}
    compare_period = "1Y" if selected_period == "1D" else selected_period
    for sym, res in all_histories.items():
        if res.df.empty:
            continue
        cleaned = clean_history(res.df)
        if not cleaned.empty:
            filtered = filter_by_period(cleaned, compare_period)
            if len(filtered) >= 2:
                series_map[sym] = filtered

    avail = [r for r in summaries if r["available"] and r["change_pct"] is not None]
    adv_tracked = sum(1 for r in avail if r["change_pct"] > 0)
    dec_tracked = sum(1 for r in avail if r["change_pct"] < 0)
    unc_tracked = sum(1 for r in avail if r["change_pct"] == 0)

    breadth_source = f"Across {len(avail)} tracked PSX stocks"
    adv_n, dec_n, unc_n = adv_tracked, dec_tracked, unc_tracked
    if psx_snap.breadth:
        total_psx = len(psx_snap.quotes) if psx_snap.quotes else 0
        adv_frac = psx_snap.breadth.get("Advances") or psx_snap.breadth.get("advances")
        dec_frac = psx_snap.breadth.get("Declines") or psx_snap.breadth.get("declines")
        unc_frac = psx_snap.breadth.get("Unchanged") or psx_snap.breadth.get("unchanged")
        if total_psx > 0 and adv_frac is not None and dec_frac is not None:
            adv_n = round(float(adv_frac) * total_psx) if float(adv_frac) <= 1 else int(adv_frac)
            dec_n = round(float(dec_frac) * total_psx) if float(dec_frac) <= 1 else int(dec_frac)
            unc_n = round(float(unc_frac or 0) * total_psx) if float(unc_frac or 0) <= 1 else int(unc_frac or 0)
            breadth_source = f"PSX market breadth ({total_psx} symbols via psx-dps)"

    c_left, c_right = st.columns([1.85, 1])
    with c_left:
        if series_map:
            st.plotly_chart(
                build_market_performance_chart(series_map),
                width="stretch",
                theme=None,
                config={"displayModeBar": True},
            )
        else:
            st.info("Not enough historical data loaded to plot market performance comparison.")

    with c_right:
        st.markdown(
            '<div class="term-card" style="padding-bottom:0.55rem;">'
            '<div class="term-card-head">'
            '<span class="term-card-title">Market strength</span>'
            f'<span class="term-card-tag">{escape(breadth_source)}</span>'
            '</div>',
            unsafe_allow_html=True,
        )
        st.plotly_chart(
            build_market_strength_gauge(adv_n, dec_n, unc_n),
            width="stretch",
            theme=None,
            config={"displayModeBar": False},
        )
        st.markdown(
            f'<div class="breadth-row"><span><span style="color:#22c55e;">●</span> Advancers</span><strong>{adv_n}</strong></div>'
            f'<div class="breadth-row"><span><span style="color:#ef4444;">●</span> Decliners</span><strong>{dec_n}</strong></div>'
            f'<div class="breadth-row"><span><span style="color:#83948d;">●</span> Unchanged</span><strong>{unc_n}</strong></div>'
            '</div>',
            unsafe_allow_html=True,
        )


def _render_watchlist_and_movers(summaries: list[dict[str, Any]]) -> None:
    st.markdown(
        '<div class="sec-eyebrow">WATCHLIST & MARKET MOVERS</div>'
        '<div class="sec-title">Keep an eye on what matters</div>'
        '<div class="sec-sub">Real daily session performance across tracked PSX companies</div>',
        unsafe_allow_html=True,
    )

    watch_rows = [r for r in summaries if r["symbol"] in st.session_state.watchlist and r["available"]]
    avail = [r for r in summaries if r["available"] and r["change_pct"] is not None]
    gainers = sorted([r for r in avail if r["change_pct"] > 0], key=lambda x: x["change_pct"], reverse=True)[:4]
    losers = sorted([r for r in avail if r["change_pct"] < 0], key=lambda x: x["change_pct"])[:4]

    c1, c2, c3 = st.columns(3)
    with c1:
        _render_mover_card(
            "Your watchlist",
            f"{len(st.session_state.watchlist)} stocks",
            "",
            watch_rows,
            "No starred stocks with available data.",
        )
    with c2:
        _render_mover_card("Top gainers", "Latest", "gain", gainers, "No advancers in latest session.")
    with c3:
        _render_mover_card("Top losers", "Latest", "loss", losers, "No decliners in latest session.")

    # 4-card summary strip
    total_vol = sum(float(r["volume"]) for r in summaries if r["available"] and r["volume"] is not None and not pd.isna(r["volume"]))
    adv_c = sum(1 for r in avail if r["change_pct"] > 0)
    dec_c = sum(1 for r in avail if r["change_pct"] < 0)

    s_cols = st.columns(4)
    stat_items = [
        ("Tracked volume", _fmt_compact_vol(total_vol), "Combined latest session shares"),
        ("Active tracked", f"{sum(1 for r in summaries if r['available'])} / {len(summaries)}", "Symbols with valid data"),
        ("Advancers", str(adv_c), f"Of {len(avail)} tracked companies"),
        ("Decliners", str(dec_c), f"Of {len(avail)} tracked companies"),
    ]
    for col, (lbl, val, sub) in zip(s_cols, stat_items):
        with col:
            st.markdown(
                f'<div class="summary-card">'
                f'<div class="summary-label">{escape(lbl)}</div>'
                f'<div class="summary-val">{escape(val)}</div>'
                f'<div class="summary-sub">{escape(sub)}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )


def _render_active_stocks_table(summaries: list[dict[str, Any]]) -> None:
    st.markdown(
        '<div class="sec-eyebrow">ACTIVE STOCKS</div>'
        '<div class="sec-title">Selected PSX companies</div>'
        '<div class="sec-sub">Prices in PKR · Missing values shown as empty/N/A</div>',
        unsafe_allow_html=True,
    )
    table_rows = []
    for r in summaries:
        table_rows.append(
            {
                "Symbol": r["symbol"],
                "Company Name": r["name"],
                "Sector": r["sector"],
                "Current Price": r["price"],
                "Change": r["change"],
                "% Change": r["change_pct"],
                "Volume": r["volume"],
                "Watch": "★" if r["symbol"] in st.session_state.watchlist else "☆",
                "Source": r["source"],
            }
        )
    df = pd.DataFrame(table_rows)
    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        column_config={
            "Current Price": st.column_config.NumberColumn("Current Price (PKR)", format="%.2f"),
            "Change": st.column_config.NumberColumn("Change (PKR)", format="%+.2f"),
            "% Change": st.column_config.NumberColumn("% Change", format="%+.2f%%"),
            "Volume": st.column_config.NumberColumn("Volume", format="%d"),
        },
    )


def _render_stock_analysis_section(
    symbol: str,
    company_name: str,
    fetch_result: FetchResult,
    cleaned_full: pd.DataFrame,
    selected_period: str,
) -> None:
    sector = PSX_SECTORS.get(symbol, "Equities")
    st.markdown(
        f'<div class="sec-eyebrow">STOCK ANALYSIS</div>'
        f'<div class="sec-title">{escape(company_name)}</div>'
        f'<div class="sec-sub">{escape(symbol)} · {escape(sector)} · Price history in PKR</div>',
        unsafe_allow_html=True,
    )

    if selected_period == "1D":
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
                f"Intraday source: PSX Data Portal (Delayed / latest available) · "
                f"Newest tick: {latest_tick_str} · Fetched: {intra_fetched}"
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
            st.caption(f"Drag the lower slider to zoom into a period · {len(filtered_df)} sessions")

            c_left, c_right = st.columns([1.35, 1])
            with c_left:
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
            with c_right:
                st.plotly_chart(
                    build_volume_chart(filtered_df, symbol),
                    width="stretch",
                    theme=None,
                    config={"displayModeBar": True},
                )

    st.markdown(
        '<div class="sec-eyebrow">HISTORICAL DATA</div>'
        '<div class="sec-title">OHLCV table & CSV export</div>',
        unsafe_allow_html=True,
    )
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


def _render_dashboard(active_nav: str) -> None:
    symbol = st.session_state.selected_symbol
    selected_period = st.session_state.selected_period
    company_name = PSX_STOCKS[symbol]

    with st.spinner("Loading PSX market data..."):
        all_histories = _cached_fetch_all_histories(period="1y")
        psx_snap = _cached_psx_overview()

    summaries = _build_stock_summaries(all_histories, psx_snap)
    _render_ticker_strip(psx_snap, summaries)

    fetch_result = all_histories[symbol]
    cleaned_full = clean_history(fetch_result.df) if not fetch_result.df.empty else pd.DataFrame()
    metrics = compute_summary_metrics(cleaned_full)
    newest_date_str = metrics["latest_date"] or "N/A"
    fetched_time_str = fetch_result.fetched_at.strftime("%Y-%m-%d %H:%M:%S PKT")

    # Hero header
    pill_cls = _fresh_pill_cls(fetch_result.freshness_label)
    live_badge = "Delayed / latest available" if symbol in psx_snap.quotes else fetch_result.freshness_label
    if symbol in psx_snap.quotes:
        pill_cls = "delayed"
        source_display = "psx-dps (PSX Data Portal)"
    else:
        source_display = fetch_result.source_label

    st.markdown(
        '<div class="hero-row">'
        '<div>'
        '<div class="hero-eyebrow">● PSX MARKET INTELLIGENCE</div>'
        '<div class="hero-title">Your market, at a glance.</div>'
        '<div class="hero-sub">Track price momentum, trading activity and market breadth across Pakistan’s leading companies.</div>'
        '</div>'
        '<div class="hero-freshness">'
        f'<span class="fresh-pill {pill_cls}">● {escape(live_badge)}</span>'
        f'<span>{escape(source_display)}</span>'
        f'<span>· Data: {escape(newest_date_str)}</span>'
        f'<span>· Fetched: {escape(fetched_time_str)}</span>'
        '</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # Control bar (matches reference inline bar)
    ctrl_cols = st.columns([2.2, 0.45, 2.2, 0.7])
    with ctrl_cols[0]:
        picked = st.selectbox(
            "Stock",
            options=list(PSX_STOCKS.keys()),
            index=list(PSX_STOCKS.keys()).index(symbol),
            format_func=lambda s: f"{s} — {PSX_STOCKS[s]}",
            label_visibility="collapsed",
        )
        if picked != st.session_state.selected_symbol:
            st.session_state.selected_symbol = picked
            st.rerun()

    with ctrl_cols[1]:
        is_watched = symbol in st.session_state.watchlist
        star_label = "★" if is_watched else "☆"
        if st.button(star_label, help="Toggle watchlist", width="stretch"):
            if is_watched:
                st.session_state.watchlist.remove(symbol)
            else:
                st.session_state.watchlist.append(symbol)
            st.rerun()

    with ctrl_cols[2]:
        p_cols = st.columns(len(PERIOD_OPTIONS))
        for p_col, p in zip(p_cols, PERIOD_OPTIONS):
            btn_type = "primary" if p == selected_period else "secondary"
            if p_col.button(p, type=btn_type, width="stretch", key=f"period_{p}"):
                st.session_state.selected_period = p
                st.rerun()

    with ctrl_cols[3]:
        if st.button("↻ Refresh", width="stretch", key="inline_refresh"):
            st.cache_data.clear()
            st.rerun()

    # Source fallback notifications
    if fetch_result.source == "cache":
        st.warning(f"Showing cached data from {newest_date_str} because live sources could not be reached.")
    elif fetch_result.source == "psx_eod":
        st.info(
            "Using PSX Data Portal (EOD) fallback. High/Low values are omitted by this endpoint, "
            "so candlestick and Day High/Low are hidden."
        )
    if fetch_result.df.empty and symbol not in psx_snap.quotes:
        st.error(
            f"Unable to load real market data for {symbol} ({company_name}). "
            "No fallback data is available."
        )
        if fetch_result.error:
            with st.expander("Technical error details"):
                st.write(fetch_result.error)

    # KPI Row
    if not cleaned_full.empty or symbol in psx_snap.quotes:
        # Enrich KPI dict from live psx-dps quote if available
        kpi_metrics = dict(metrics)
        live_q = psx_snap.quotes.get(symbol)
        if live_q:
            for k_out, k_in in [
                ("current_price", "close"),
                ("previous_close", "ldcp"),
                ("change", "change"),
                ("change_pct", "percentChange"),
                ("day_high", "high"),
                ("day_low", "low"),
                ("volume", "volume"),
            ]:
                if live_q.get(k_in) is not None:
                    kpi_metrics[k_out] = live_q[k_in]
        _render_kpi_cards(symbol, kpi_metrics, fetch_result.has_ohlc or bool(live_q), newest_date_str)

    # Route sections by sidebar navigation
    if active_nav == "Dashboard":
        if not cleaned_full.empty:
            _render_stock_analysis_section(symbol, company_name, fetch_result, cleaned_full, selected_period)
        _render_market_overview_section(all_histories, psx_snap, summaries, selected_period)
        _render_watchlist_and_movers(summaries)
        _render_active_stocks_table(summaries)
    elif active_nav == "Stock Analysis":
        if not cleaned_full.empty:
            _render_stock_analysis_section(symbol, company_name, fetch_result, cleaned_full, selected_period)
    elif active_nav == "Market Overview":
        _render_market_overview_section(all_histories, psx_snap, summaries, selected_period)
    elif active_nav == "Watchlist":
        _render_watchlist_and_movers(summaries)
    elif active_nav == "Active Stocks":
        _render_active_stocks_table(summaries)

    # Note about psx-dps connectivity when unreachable
    if psx_snap.error:
        st.caption(
            f"Live PSX feed note (`umairsandhu/psx-dps`): {psx_snap.error}. "
            "Showing real Yahoo Finance / local CSV cache data where available."
        )


def main() -> None:
    _load_css()
    _init_session_state()

    with st.sidebar:
        st.markdown(
            '<div class="brand-wrap">'
            '<div class="brand-icon">↗</div>'
            '<div>'
            '<div class="brand-title">PSX <span>Finance</span></div>'
            '<div class="brand-sub">Market Terminal</div>'
            '</div>'
            '</div>',
            unsafe_allow_html=True,
        )

        st.markdown('<div class="sidebar-section-label">Workspace</div>', unsafe_allow_html=True)
        active_nav = st.radio(
            "Navigation",
            options=NAV_OPTIONS,
            index=0,
            label_visibility="collapsed",
        )

        st.markdown('<div class="sidebar-section-label">Preferences</div>', unsafe_allow_html=True)
        refresh_label = st.selectbox(
            "Auto-Refresh Interval",
            options=list(REFRESH_OPTIONS.keys()),
            index=0,
        )
        refresh_every = REFRESH_OPTIONS[refresh_label]

        if st.button("Refresh All Data", width="stretch", key="sidebar_refresh"):
            st.cache_data.clear()
            st.rerun()

        status_text = (
            "psx-dps client enabled for live PSX quotes, indices, breadth & intraday ticks. "
            "Falls back cleanly to Yahoo Finance (.KA) and local CSV cache."
            if HAS_PSX_DPS
            else "Yahoo Finance (.KA) & local CSV cache active."
        )
        today_str = now_pkt().strftime("%d %b %Y")
        st.markdown(
            '<div class="sidebar-status-card">'
            '<div class="sidebar-status-title"><span class="sidebar-status-dot"></span> Real market data</div>'
            f'<div class="sidebar-status-body">{escape(status_text)}<br><br>🕒 {escape(today_str)} · PKR</div>'
            '</div>',
            unsafe_allow_html=True,
        )

    if refresh_every is not None:
        @st.fragment(run_every=refresh_every)
        def _auto_panel() -> None:
            _render_dashboard(active_nav)

        _auto_panel()
    else:
        _render_dashboard(active_nav)


if __name__ == "__main__":
    main()
