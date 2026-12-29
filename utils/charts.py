"""Plotly chart builders for PSX stocks.

Each function takes a DataFrame and returns a plotly.graph_objects.Figure.
No network calls, no Streamlit UI.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

BG_PLOT = "#0f192b"
GRID_COLOR = "rgba(148, 168, 199, 0.14)"
TEXT_COLOR = "#e8eef7"
BLUE_CLOSE = "#38bdf8"
AMBER_SMA20 = "#f59e0b"
PURPLE_SMA50 = "#a78bfa"
GREEN_UP = "#22c55e"
RED_DOWN = "#ef4444"


def _apply_dark_layout(fig: go.Figure, title: str, yaxis_title: str, height: int = 380, hide_weekends: bool = True) -> go.Figure:
    fig.update_layout(
        template="plotly_dark",
        title=dict(text=title, font=dict(size=15, color=TEXT_COLOR)),
        paper_bgcolor=BG_PLOT,
        plot_bgcolor=BG_PLOT,
        font=dict(color=TEXT_COLOR),
        height=height,
        margin=dict(l=48, r=24, t=48, b=36),
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            bgcolor="rgba(0,0,0,0)",
        ),
        xaxis=dict(
            showgrid=True,
            gridcolor=GRID_COLOR,
            rangeslider=dict(visible=False),
        ),
        yaxis=dict(
            title=yaxis_title,
            showgrid=True,
            gridcolor=GRID_COLOR,
        ),
    )
    if hide_weekends:
        fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


def build_close_sma_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    """Line chart of Close price with SMA 20 and SMA 50 overlays."""
    fig = go.Figure()

    if not df.empty:
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["Close"],
                mode="lines",
                name="Close (PKR)",
                line=dict(color=BLUE_CLOSE, width=2.2),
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
                    line=dict(color=AMBER_SMA20, width=1.6, dash="solid"),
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
                    line=dict(color=PURPLE_SMA50, width=1.6, dash="dash"),
                    hovertemplate="SMA 50: PKR %{y:,.2f}<extra></extra>",
                )
            )

    return _apply_dark_layout(fig, f"{symbol} — Close Price & Moving Averages", "Price (PKR)", height=390, hide_weekends=True)


def build_candlestick_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    """Candlestick chart for rows containing real Open, High, Low, and Close."""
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
                increasing_line_color=GREEN_UP,
                increasing_fillcolor=GREEN_UP,
                decreasing_line_color=RED_DOWN,
                decreasing_fillcolor=RED_DOWN,
            )
        )

    return _apply_dark_layout(fig, f"{symbol} — Candlestick (OHLC)", "Price (PKR)", height=390, hide_weekends=True)


def build_volume_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    """Bar chart of trading volume colored by daily price direction."""
    fig = go.Figure()

    if not df.empty and "Volume" in df.columns:
        colors: list[str] = []
        for idx in range(len(df)):
            chg = df["Change"].iloc[idx] if "Change" in df.columns else None
            if chg is None or pd.isna(chg) or chg == 0:
                colors.append("#64748b")
            elif chg > 0:
                colors.append(GREEN_UP)
            else:
                colors.append(RED_DOWN)

        fig.add_trace(
            go.Bar(
                x=df["Date"],
                y=df["Volume"],
                name="Volume",
                marker_color=colors,
                hovertemplate="<b>%{x|%Y-%m-%d}</b><br>Volume: %{y:,.0f}<extra></extra>",
            )
        )

    return _apply_dark_layout(fig, f"{symbol} — Trading Volume", "Shares", height=270, hide_weekends=True)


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
                line=dict(color=BLUE_CLOSE, width=2.0),
                fill="tozeroy",
                fillcolor="rgba(56, 189, 248, 0.12)",
                hovertemplate="<b>%{x|%Y-%m-%d %H:%M PKT}</b><br>Price: PKR %{y:,.2f}<extra></extra>",
            )
        )

    return _apply_dark_layout(
        fig,
        f"{symbol} — Intraday Price (1D, PKT)",
        "Price (PKR)",
        height=390,
        hide_weekends=False,
    )
