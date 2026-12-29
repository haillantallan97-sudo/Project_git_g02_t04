"""Interactive Dash dashboard: NVIDIA (NVDA) versus the NASDAQ-100 (NDX).

    python -m market_monitor.app            # development server
    gunicorn market_monitor.app:server      # production server (Linux)

Data flow (two main callbacks)::

    controls, refresh button, timer
        -> load_data():  get_prices() then analyze()  -> dcc.Store (JSON)
        -> render():     dcc.Store -> KPI cards, charts, tables, messages

Prices come from the data layer and every figure from the analytics module:
nothing financial is calculated here. No data is fetched at import time.
"""

from __future__ import annotations

import logging
import math
import os
import threading
from datetime import date, datetime, timezone
from io import StringIO
from pathlib import Path

import pandas as pd
from dash import Dash, Input, Output, dcc, html
from dash.exceptions import PreventUpdate

from .analytics import analyze
from .charts import empty_figure, label, line_figure
from .contracts import BENCHMARK, INSTRUMENT, AnalysisResult, PriceData
from .providers.base import ProviderError
from .providers.service import get_prices

logger = logging.getLogger(__name__)

TICKERS = [INSTRUMENT, BENCHMARK]
NOT_AVAILABLE = "N/A"

PERIODS = {
    "1M": pd.DateOffset(months=1),
    "3M": pd.DateOffset(months=3),
    "6M": pd.DateOffset(months=6),
    "YTD": None,  # from 1 January
    "1Y": pd.DateOffset(years=1),
    "3Y": pd.DateOffset(years=3),
    "5Y": pd.DateOffset(years=5),
}
CUSTOM = "Custom"

PROVIDERS = {"auto": "Auto", "yahoo": "Yahoo", "bloomberg": "Bloomberg", "demo": "Demo (synthetic)"}

#: Refresh choices in minutes. Shorter ones would only re-read the data cache,
#: whose default lifetime is 15 minutes (MM_CACHE_TTL).
REFRESH_MINUTES = {0: "Off", 15: "15 min", 30: "30 min", 60: "1 h"}

#: Two sessions never download at the same time: yfinance keeps global state,
#: and the second session then finds the data in the cache.
_download_lock = threading.Lock()


# --------------------------------------------------------------------------- #
# Formatting
# --------------------------------------------------------------------------- #
def _is_missing(value) -> bool:
    return value is None or not math.isfinite(value)


def format_percent(value: float | None, signed: bool = False) -> str:
    """0.1234 -> "12.34%"; an undefined value -> "N/A"."""
    if _is_missing(value):
        return NOT_AVAILABLE
    return f"{value:+.2%}" if signed else f"{value:.2%}"


def format_points(value: float | None) -> str:
    """Difference between two percentages: 0.05 -> "+5.00 pp"."""
    return NOT_AVAILABLE if _is_missing(value) else f"{value * 100:+.2f} pp"


def format_ratio(value: float | None) -> str:
    return NOT_AVAILABLE if _is_missing(value) else f"{value:.2f}"


def format_timestamp(value: str | None) -> str:
    """ISO timestamp -> "2025-01-17 14:30 UTC"."""
    if not value:
        return NOT_AVAILABLE
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return f"{moment:%Y-%m-%d %H:%M} UTC"


# --------------------------------------------------------------------------- #
# Data loading
# --------------------------------------------------------------------------- #
def resolve_period(period: str, custom_start, custom_end, today: date | None = None) -> tuple[str, str]:
    """Start and end ISO dates of the selected period (both included).

    Presets are computed from today's date at every call, so a dashboard left
    open overnight moves on to the new day.
    """
    if period == CUSTOM:
        if not custom_start or not custom_end:
            raise ValueError("Select both a start date and an end date.")
        return str(custom_start)[:10], str(custom_end)[:10]
    today = today or date.today()
    if period == "YTD":
        start = date(today.year, 1, 1)
    else:
        start = (pd.Timestamp(today) - PERIODS[period]).date()
    return start.isoformat(), today.isoformat()


def to_store(data: PriceData, analysis: AnalysisResult) -> dict:
    """JSON-compatible version of the results, kept in the browser (dcc.Store)."""
    return {
        "error": None,
        "source": data.source,
        "as_of": data.as_of,
        "is_demo": data.is_demo,
        "warning": data.warning,
        "metrics": analysis.metrics,
        "series": analysis.time_series.reset_index().to_json(orient="split", date_format="iso"),
    }


def read_series(store: dict) -> pd.DataFrame:
    """Rebuild ``AnalysisResult.time_series`` from the store."""
    series = pd.read_json(StringIO(store["series"]), orient="split", convert_dates=["date"])
    return series.set_index("date")


def load_data(period, custom_start, custom_end, provider, risk_free_percent, _clicks=None, _ticks=None) -> dict:
    """Callback: get the prices, analyse them and store the result.

    A failure never crashes the page: its message is stored and displayed.
    ``_clicks`` and ``_ticks`` (button and timer) only trigger the callback.
    """
    try:
        if risk_free_percent is None:
            raise ValueError("The risk-free rate must be a number (in %).")
        start, end = resolve_period(period, custom_start, custom_end)
        with _download_lock:
            data = get_prices(TICKERS, start, end, provider=provider)
        analysis = analyze(data.prices, INSTRUMENT, BENCHMARK,
                           annual_risk_free_rate=risk_free_percent / 100)
        store = to_store(data, analysis)
    except ProviderError as exc:
        store = {"error": f"Market data unavailable. {exc}"}
    except ValueError as exc:
        store = {"error": f"Analysis not possible. {exc}"}
    except Exception:  # last resort: details go to the server log, not to the user
        logger.exception("Unexpected error while loading the dashboard")
        store = {"error": "Unexpected error. See the server log for details."}
    store["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return store


# --------------------------------------------------------------------------- #
# Page components
# --------------------------------------------------------------------------- #
def data_status(store: dict) -> tuple[str, str]:
    """(text, CSS class) describing truthfully where the data comes from."""
    if store["error"]:
        return "✕ Unavailable", "status-error"
    if store["is_demo"]:
        return "⚠ Demo: synthetic prices", "status-warning"
    if store["source"].startswith("cache ("):  # fallback after a provider failure
        return "⚠ Old cached data", "status-warning"
    if store["source"].endswith("(cache)"):  # recent download, reused
        return "✓ Recent cached data", "status-ok"
    return "✓ Downloaded", "status-ok"


def status_bar(store: dict) -> list:
    text, css_class = data_status(store)
    items = [html.Span(text, className=f"status {css_class}")]
    details = []
    if not store["error"]:
        series = read_series(store)
        details = [
            ("Source", store["source"]),
            ("Data retrieved", format_timestamp(store["as_of"])),
            ("Sessions", f"{series.index[0]:%Y-%m-%d} to {series.index[-1]:%Y-%m-%d} ({len(series)} days)"),
        ]
    details.append(("Last check", format_timestamp(store["checked_at"])))
    return items + [html.Span([f"{name}: ", html.Strong(value)]) for name, value in details]


def message_box(store: dict):
    """Error or warning shown above the results, or nothing."""
    if store["error"]:
        return html.Div([html.Strong("✕ Error. "), store["error"]], className="message message-error", role="alert")
    if store["is_demo"]:
        return html.Div([html.Strong("⚠ Demo mode, not market data. "), store["warning"]],
                        className="message message-warning", role="alert")
    if store["warning"]:
        return html.Div([html.Strong("⚠ Warning. "), store["warning"]],
                        className="message message-warning", role="status")
    return None


def kpi_cards(metrics: dict) -> list:
    """The six KPI cards; an empty ``metrics`` gives N/A everywhere."""
    get = metrics.get
    cards = [
        ("Performance", format_percent(get("instrument_total_return"), signed=True),
         f"NDX {format_percent(get('benchmark_total_return'), signed=True)} · "
         f"gap {format_points(get('relative_performance'))}"),
        ("Volatility (annualized)", format_percent(get("instrument_annualized_volatility")),
         f"NDX {format_percent(get('benchmark_annualized_volatility'))}"),
        ("Max drawdown", format_percent(get("instrument_max_drawdown")),
         f"NDX {format_percent(get('benchmark_max_drawdown'))}"),
        ("Sharpe ratio", format_ratio(get("instrument_sharpe")),
         f"NDX {format_ratio(get('benchmark_sharpe'))}"),
        ("Beta", format_ratio(get("beta")), "NVDA relative to NDX"),
        ("Correlation", format_ratio(get("correlation")), "Daily returns, NVDA / NDX"),
    ]
    return [
        html.Div([
            html.Div(title, className="kpi-title"),
            html.Div(value, className="kpi-value"),
            html.Div(comparison, className="kpi-comparison"),
        ], className="card kpi")
        for title, value, comparison in cards
    ]


def _table(header: list[str], rows: list[list[str]]) -> html.Div:
    return html.Div(html.Table([
        html.Thead(html.Tr([html.Th(cell, scope="col") for cell in header])),
        html.Tbody([html.Tr([html.Td(cell) for cell in row]) for row in rows]),
    ]), className="table-wrapper")


def risk_table(metrics: dict) -> html.Div:
    """Side-by-side comparison of the metrics that exist for both instruments."""
    rows = [
        ("Total return", "total_return", lambda v: format_percent(v, signed=True)),
        ("Annualized volatility", "annualized_volatility", format_percent),
        ("Maximum drawdown", "max_drawdown", format_percent),
        ("Sharpe ratio", "sharpe", format_ratio),
    ]
    return _table(
        ["Indicator", INSTRUMENT, BENCHMARK],
        [[name, fmt(metrics.get(f"instrument_{key}")), fmt(metrics.get(f"benchmark_{key}"))]
         for name, key, fmt in rows],
    )


def daily_table(series: pd.DataFrame, sessions: int = 20) -> html.Div:
    """Values behind the charts, latest session first."""
    rows = [
        [f"{day:%Y-%m-%d}",
         f"{row.instrument_close:,.2f}", format_percent(row.instrument_return, signed=True),
         f"{row.benchmark_close:,.2f}", format_percent(row.benchmark_return, signed=True)]
        for day, row in series.tail(sessions).iloc[::-1].iterrows()
    ]
    return _table(["Date", "NVDA close (USD)", "NVDA return", "NDX close (points)", "NDX return"], rows)


# --------------------------------------------------------------------------- #
# Display callbacks
# --------------------------------------------------------------------------- #
def render(store: dict, tickers: list[str] | None) -> tuple:
    """Callback: turn the stored result into the visible page."""
    if not store:
        # Controls can change before the initial data request finishes.
        raise PreventUpdate
    visible = [t for t in TICKERS if t in (tickers or [])]  # fixed order
    metrics = {} if store["error"] else store["metrics"]
    header = (message_box(store), status_bar(store), kpi_cards(metrics), risk_table(metrics))

    if store["error"]:
        blank = empty_figure("No data to display")
        return (*header, blank, blank, blank, blank, blank, "No data to display")

    series = read_series(store)
    options = {
        "is_demo": store["is_demo"],
        "uirevision": f"{series.index[0]:%Y%m%d}-{store['is_demo']}",
    }

    def chart(measure, shown, **style):
        if not shown:
            return empty_figure("Not selected")
        return line_figure(series, measure, shown, **style, **options)

    return (
        *header,
        chart("base100", visible, y_format=".1f", y_title="Base 100", reference=100),
        chart("close", [t for t in visible if t == INSTRUMENT], y_format=",.2f", y_title="USD"),
        chart("close", [t for t in visible if t == BENCHMARK], y_format=",.0f", y_title="Index points"),
        chart("cumulative_return", visible, y_format=".1%", y_title="Cumulative return", reference=0),
        chart("drawdown", visible, y_format=".1%", y_title="Drawdown", reference=0),
        daily_table(series),
    )


def toggle_custom_dates(period: str) -> dict:
    """Callback: the date picker only appears for the "Custom" period."""
    return {} if period == CUSTOM else {"display": "none"}


def set_timer(minutes: int) -> tuple[int, bool]:
    """Callback: (interval in ms, disabled) of the refresh timer.

    The 10 extra seconds make sure that a 15-minute refresh happens just after
    the 15-minute cache has expired, and not just before.
    """
    return ((minutes or 15) * 60 + 10) * 1000, not minutes


# --------------------------------------------------------------------------- #
# Layout and application
# --------------------------------------------------------------------------- #
def _control(title: str, component, css_class: str = "") -> html.Div:
    return html.Div([html.Div(title, className="control-title"), component], className=f"control {css_class}")


def _choices(component_id: str, options: dict, value) -> dcc.RadioItems:
    return dcc.RadioItems(id=component_id, options=[{"label": text, "value": key} for key, text in options.items()],
                          value=value, className="choices", inline=True)


def _chart_card(title: str, graph_id: str, note: str, css_class: str = "") -> html.Section:
    return html.Section([
        html.H2(title),
        html.P(note, className="note"),
        # Dash gives the graph a height of 100%: the height is set on its container.
        html.Div(dcc.Graph(
            id=graph_id, figure=empty_figure("Loading…"), responsive=True,
            config={"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]},
        ), className="chart"),
    ], className=f"card {css_class}")


def build_layout() -> html.Div:
    """Page layout. Dash calls it at every page load, so the dates stay current."""
    today = date.today()
    one_year_ago = (pd.Timestamp(today) - pd.DateOffset(years=1)).date()
    periods = {name: name for name in [*PERIODS, CUSTOM]}

    return html.Div([
        dcc.Store(id="store"),
        dcc.Interval(id="timer", interval=set_timer(15)[0]),

        html.Header([
            html.Div([
                html.H1("Market Monitor"),
                html.P(f"{label(INSTRUMENT)} versus {label(BENCHMARK)} · daily closing prices"),
            ]),
            html.Button("Refresh", id="refresh", n_clicks=0),
        ]),

        html.Div([
            _control("Period", _choices("period", periods, "1Y")),
            html.Div(_control("Dates", dcc.DatePickerRange(
                id="dates", start_date=one_year_ago, end_date=today, max_date_allowed=today,
                display_format="YYYY-MM-DD", first_day_of_week=1, minimum_nights=1,
            )), id="custom-dates", style=toggle_custom_dates("1Y")),
            _control("Charted instruments", dcc.Checklist(
                id="tickers", options=[{"label": label(t), "value": t} for t in TICKERS],
                value=TICKERS, className="choices", inline=True)),
            _control("Data source", _choices("provider", PROVIDERS, os.getenv("MM_PROVIDER", "auto"))),
            _control("Auto refresh", _choices("refresh-minutes", REFRESH_MINUTES, 15)),
            _control("Risk-free rate (% per year)", dcc.Input(
                id="risk-free", type="number", value=0, min=0, max=20, step="any", debounce=True)),
        ], className="card controls"),

        html.Div(id="message"),
        dcc.Loading(html.Div(id="status", className="status-bar"), type="dot", color="#efefef"),
        html.Div(kpi_cards({}), id="kpis", className="kpis"),

        html.Main([
            _chart_card("Relative performance", "base100-chart",
                        "Both series start at 100 on the first common session.", "wide"),
            _chart_card(f"Price: {label(INSTRUMENT)}", "instrument-chart", "Adjusted close, in USD."),
            _chart_card(f"Price: {label(BENCHMARK)}", "benchmark-chart", "Close, in index points."),
            _chart_card("Cumulative return", "return-chart", "Since the first session of the period."),
            _chart_card("Drawdown", "drawdown-chart", "Decline from the highest close since the start of the period."),
            html.Section([
                html.H2("Risk indicators"),
                html.P("Same period and same trading days for both instruments.", className="note"),
                html.Div(risk_table({}), id="risk-table"),
            ], className="card wide"),
            html.Details([
                html.Summary("Latest 20 sessions"),
                html.Div(id="daily-table"),
            ], className="card wide"),
        ], className="charts"),

        html.Footer("Educational project, ESILV. Past performance does not predict future results. "
                    "This is not investment advice."),
    ], className="page")


def create_app() -> Dash:
    """Build the Dash application. No market data is fetched here."""
    app = Dash("market_monitor", title="Market Monitor",
               assets_folder=str(Path(__file__).resolve().parent / "assets"),
               meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}])
    app.layout = build_layout

    # Callbacks are plain functions, registered here: tests can call them directly.
    app.callback(
        Output("store", "data"),
        Input("period", "value"),
        Input("dates", "start_date"),
        Input("dates", "end_date"),
        Input("provider", "value"),
        Input("risk-free", "value"),
        Input("refresh", "n_clicks"),
        Input("timer", "n_intervals"),
    )(load_data)

    app.callback(
        Output("message", "children"),
        Output("status", "children"),
        Output("kpis", "children"),
        Output("risk-table", "children"),
        Output("base100-chart", "figure"),
        Output("instrument-chart", "figure"),
        Output("benchmark-chart", "figure"),
        Output("return-chart", "figure"),
        Output("drawdown-chart", "figure"),
        Output("daily-table", "children"),
        Input("store", "data"),
        Input("tickers", "value"),
        prevent_initial_call=True,  # nothing to draw before the first load
    )(render)

    app.callback(Output("custom-dates", "style"), Input("period", "value"))(toggle_custom_dates)
    app.callback(Output("timer", "interval"), Output("timer", "disabled"),
                 Input("refresh-minutes", "value"))(set_timer)
    return app


app = create_app()
server = app.server  # WSGI entry point for gunicorn

if __name__ == "__main__":
    app.run(host=os.getenv("MM_HOST", "127.0.0.1"), port=int(os.getenv("MM_PORT", "8050")),
            debug=os.getenv("MM_DEBUG") == "1")
