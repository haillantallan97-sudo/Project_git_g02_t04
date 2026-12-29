"""Plotly figures of the dashboard.

This module only draws: every series comes from ``analyze()`` (see
docs/INTERFACES.md), nothing is calculated here.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from .contracts import BENCHMARK, INSTRUMENT
from .providers.tickers import SYMBOLS

#: Internal ticker -> column prefix used by analyze().
PREFIXES = {INSTRUMENT: "instrument", BENCHMARK: "benchmark"}

#: One fixed colour per instrument, also used in assets/style.css.
#: The pair stays distinguishable for colour-blind readers.
COLORS = {INSTRUMENT: "#00a888", BENCHMARK: "#338ced"}

SURFACE = "#191919"
TEXT = "#efefef"
MUTED = "#9c9c9c"
GRID = "#303030"
AXIS = "#474747"


def label(ticker: str) -> str:
    """Display name, e.g. "NVIDIA (NVDA)"."""
    return f"{SYMBOLS[ticker]['name']} ({ticker})"


def _layout(fig: go.Figure, y_format: str, y_title: str, uirevision: str | None) -> go.Figure:
    """Style shared by all the figures."""
    fig.update_layout(
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font={"family": "system-ui, 'Segoe UI', sans-serif", "size": 12, "color": MUTED},
        margin={"l": 60, "r": 20, "t": 34, "b": 36},
        hovermode="x unified",
        hoverlabel={"bgcolor": "#262626", "bordercolor": AXIS, "font": {"color": TEXT}},
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom"},
        # Same uirevision = the user's zoom survives an automatic refresh.
        uirevision=uirevision,
    )
    fig.update_xaxes(showgrid=False, linecolor=AXIS, hoverformat="%d %b %Y")
    fig.update_yaxes(gridcolor=GRID, zeroline=False, tickformat=y_format,
                     title={"text": y_title, "font": {"size": 11}})
    return fig


def _add_demo_watermark(fig: go.Figure) -> None:
    """Written inside the figure, so that it also appears on exported images."""
    fig.add_annotation(
        text="SYNTHETIC DATA", name="demo", xref="paper", yref="paper", x=0.5, y=0.5,
        showarrow=False, font={"size": 30, "color": "rgba(251,179,21,0.25)"},
    )


def line_figure(
    series: pd.DataFrame,
    measure: str,
    tickers: list[str],
    *,
    y_format: str,
    y_title: str,
    reference: float | None = None,
    is_demo: bool = False,
    uirevision: str | None = None,
) -> go.Figure:
    """One line per ticker for a measure of ``AnalysisResult.time_series``.

    ``measure`` is the end of the column name: "close", "base100",
    "cumulative_return" or "drawdown". ``reference`` draws a horizontal line
    (100 for base 100, 0 for returns).
    """
    fig = go.Figure()
    for ticker in tickers:
        fig.add_scatter(
            x=series.index,
            y=series[f"{PREFIXES[ticker]}_{measure}"],
            name=label(ticker),
            mode="lines",
            line={"color": COLORS[ticker], "width": 2},
            hovertemplate=f"%{{y:{y_format}}}",
        )
    if reference is not None:
        fig.add_hline(y=reference, line={"color": AXIS, "width": 1})
    _layout(fig, y_format, y_title, uirevision)
    fig.update_layout(showlegend=len(tickers) > 1)
    if is_demo:
        _add_demo_watermark(fig)
    return fig


def empty_figure(message: str) -> go.Figure:
    """Blank figure with a message, instead of misleading empty axes."""
    fig = go.Figure()
    _layout(fig, "", "", None)
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    fig.add_annotation(text=message, xref="paper", yref="paper", x=0.5, y=0.5,
                       showarrow=False, font={"size": 14, "color": MUTED})
    return fig
