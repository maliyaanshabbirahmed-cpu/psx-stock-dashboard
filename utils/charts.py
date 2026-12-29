"""Plotly chart builders for PSX Finance Market Terminal.

Each function takes a DataFrame (or dict of DataFrames) and returns a Figure.
No network calls, no Streamlit UI.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

BG_CARD = "#0c1210"
GRID_COLOR = "rgba(131, 148, 141, 0.12)"
TEXT_PRIMARY = "#edf4f0"
TEXT_MUTED = "#83948d"
EMERALD = "#22c55e"
EMERALD_FILL = "rgba(34, 197, 94, 0.08)"
SKY_SMA20 = "#38bdf8"
AMBER_SMA50 = "#f59e0b"
LOSS_RED = "#ef4444"

COMPARE_COLORS = ["#22c55e", "#38bdf8", "#f59e0b", "#a78bfa", "#fb7185", "#14b8a6", "#facc15"]


def _apply_terminal_layout(
    fig: go.Figure,
    title: str,
    yaxis_title: str,
    height: int = 360,
    hide_weekends: bool = True,
    show_rangeslider: bool = False,
) -> go.Figure:
    fig.update_layout(
        template="plotly_dark",
        title=dict(text=title, font=dict(size=14, color=TEXT_PRIMARY), x=0.01),
        paper_bgcolor=BG_CARD,
        plot_bgcolor=BG_CARD,
        font=dict(color=TEXT_MUTED, size=11),
        height=height,
        margin=dict(l=48, r=20, t=46, b=36),
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            bgcolor="rgba(0,0,0,0)",
            font=dict(size=11, color=TEXT_MUTED),
        ),
        xaxis=dict(
            showgrid=False,
            zeroline=False,
            rangeslider=dict(
                visible=show_rangeslider,
                thickness=0.06,
                bgcolor="rgba(16, 185, 129, 0.14)",
                bordercolor="rgba(16, 185, 129, 0.35)",
                borderwidth=1,
            ),
        ),
        yaxis=dict(
            title=yaxis_title,
            showgrid=True,
            gridcolor=GRID_COLOR,
            zeroline=False,
            side="right",
        ),
    )
    if hide_weekends:
        fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


def build_close_sma_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    """Emerald close price line with sky-blue SMA 20 and amber SMA 50 overlays."""
    fig = go.Figure()

    if not df.empty:
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["Close"],
                mode="lines",
                name="Close (PKR)",
                line=dict(color=EMERALD, width=2.2),
                fill="tozeroy",
                fillcolor=EMERALD_FILL,
                hovertemplate="<b>%{x|%Y-%m-%d}</b><br>Close: PKR %{y:,.2f}<extra></extra>",
            )
        )
        if "SMA_20" in df.columns and df["SMA_20"].notna().any():
            fig.add_trace(
                go.Scatter(
                    x=df["Date"],
                    y=df["SMA_20"],
                    mode="lines",
                    name="SMA 20",
                    line=dict(color=SKY_SMA20, width=1.4),
                    hovertemplate="SMA 20: PKR %{y:,.2f}<extra></extra>",
                )
            )
        if "SMA_50" in df.columns and df["SMA_50"].notna().any():
            fig.add_trace(
                go.Scatter(
                    x=df["Date"],
                    y=df["SMA_50"],
                    mode="lines",
                    name="SMA 50",
                    line=dict(color=AMBER_SMA50, width=1.4),
                    hovertemplate="SMA 50: PKR %{y:,.2f}<extra></extra>",
                )
            )

    return _apply_terminal_layout(
        fig,
        f"{symbol} price action",
        "PKR",
        height=390,
        hide_weekends=True,
        show_rangeslider=True,
    )


def build_candlestick_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    """Emerald/red OHLC candlestick chart."""
    fig = go.Figure()

    valid = df.dropna(subset=["Open", "High", "Low", "Close"]) if not df.empty else pd.DataFrame()
    if not valid.empty:
        fig.add_trace(
            go.Candlestick(
                x=valid["Date"],
                open=valid["Open"],
                high=valid["High"],
                low=valid["Low"],
                close=valid["Close"],
                name=symbol,
                increasing_line_color=EMERALD,
                increasing_fillcolor=EMERALD,
                decreasing_line_color=LOSS_RED,
                decreasing_fillcolor=LOSS_RED,
            )
        )

    return _apply_terminal_layout(fig, f"{symbol} candlesticks", "PKR", height=320, hide_weekends=True)


def build_volume_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    """Trading volume bar chart colored by session price direction."""
    fig = go.Figure()

    if not df.empty and "Volume" in df.columns:
        colors: list[str] = []
        for idx in range(len(df)):
            chg = df["Change"].iloc[idx] if "Change" in df.columns else None
            if chg is None or pd.isna(chg) or chg == 0:
                colors.append("#4b5c55")
            elif chg > 0:
                colors.append("rgba(34, 197, 94, 0.78)")
            else:
                colors.append("rgba(239, 68, 68, 0.78)")

        fig.add_trace(
            go.Bar(
                x=df["Date"],
                y=df["Volume"],
                name="Volume",
                marker_color=colors,
                hovertemplate="<b>%{x|%Y-%m-%d}</b><br>Volume: %{y:,.0f}<extra></extra>",
            )
        )

    return _apply_terminal_layout(fig, f"{symbol} trading volume", "Shares", height=320, hide_weekends=True)


def build_intraday_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    """Line chart of intraday ticks from PSX Data Portal (PKT timestamps)."""
    fig = go.Figure()

    if not df.empty:
        fig.add_trace(
            go.Scatter(
                x=df["Timestamp"],
                y=df["Price"],
                mode="lines",
                name="Intraday Price (PKR)",
                line=dict(color=EMERALD, width=2.1),
                fill="tozeroy",
                fillcolor=EMERALD_FILL,
                hovertemplate="<b>%{x|%Y-%m-%d %H:%M PKT}</b><br>Price: PKR %{y:,.2f}<extra></extra>",
            )
        )

    return _apply_terminal_layout(
        fig,
        f"{symbol} intraday price (1D, PKT)",
        "PKR",
        height=390,
        hide_weekends=False,
    )


def build_market_performance_chart(series_map: dict[str, pd.DataFrame]) -> go.Figure:
    """Normalized % change comparison chart across real tracked PSX stocks."""
    fig = go.Figure()

    for idx, (sym, df) in enumerate(series_map.items()):
        if df is None or df.empty or len(df) < 2:
            continue
        base = float(df["Close"].iloc[0])
        if base <= 0 or pd.isna(base):
            continue
        pct_series = ((df["Close"] - base) / base) * 100.0
        color = COMPARE_COLORS[idx % len(COMPARE_COLORS)]
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=pct_series,
                mode="lines",
                name=sym,
                line=dict(color=color, width=1.8),
                hovertemplate=f"<b>{sym}</b>: %{{y:+.2f}}%<extra></extra>",
            )
        )

    fig = _apply_terminal_layout(fig, "Market performance (% change)", "% change", height=300, hide_weekends=True)
    fig.update_yaxes(ticksuffix="%")
    return fig


def build_market_strength_gauge(advancers: int, decliners: int, unchanged: int) -> go.Figure:
    """Emerald semicircular market breadth gauge."""
    total = advancers + decliners + unchanged
    pct = (advancers / total * 100.0) if total > 0 else 0.0

    if pct >= 60:
        label = "Moderately bullish" if pct < 75 else "Bullish"
        bar_color = EMERALD
    elif pct <= 40:
        label = "Moderately bearish" if pct > 25 else "Bearish"
        bar_color = LOSS_RED
    else:
        label = "Balanced / neutral"
        bar_color = AMBER_SMA50

    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=round(pct),
            number={"suffix": "%", "font": {"size": 34, "color": TEXT_PRIMARY}},
            title={"text": f"<span style='color:{bar_color};font-size:13px'>{label}</span>", "font": {"size": 13}},
            gauge={
                "axis": {"range": [0, 100], "visible": False},
                "bar": {"color": bar_color, "thickness": 0.32},
                "bgcolor": "#1a2520",
                "borderwidth": 0,
            },
        )
    )
    fig.update_layout(
        paper_bgcolor=BG_CARD,
        plot_bgcolor=BG_CARD,
        height=205,
        margin=dict(l=20, r=20, t=22, b=8),
        font=dict(color=TEXT_PRIMARY),
    )
    return fig
