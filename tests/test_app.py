"""Dashboard tests. No network: get_prices is replaced or used in demo mode, so
the results are the same on every machine and in the CI."""

import json
import subprocess
import sys
from datetime import date

import pytest

from market_monitor import app as dashboard
from market_monitor.analytics import analyze
from market_monitor.contracts import PriceData
from market_monitor.demo import load_demo_prices
from market_monitor.providers.base import ProviderError

DEMO = ("Custom", "2025-01-06", "2025-01-17", "demo", 0)


def fake_get_prices(source="yahoo", warning=None):
    """A get_prices that returns the fixture as if it came from ``source``."""
    def get_prices(tickers, start, end, provider="auto"):
        return PriceData(load_demo_prices().prices, source, "2025-01-17T14:30:00+00:00", False, warning)
    return get_prices


def failing_get_prices(error):
    def get_prices(*args, **kwargs):
        raise error
    return get_prices


@pytest.fixture
def demo_store():
    return dashboard.load_data(*DEMO)


# --- formatting ------------------------------------------------------------- #
def test_formats():
    assert dashboard.format_percent(0.1234) == "12.34%"
    assert dashboard.format_percent(0.05, signed=True) == "+5.00%"
    assert dashboard.format_points(-0.05) == "-5.00 pp"
    assert dashboard.format_ratio(1.237) == "1.24"
    assert dashboard.format_timestamp("2025-01-17T16:30:00+02:00") == "2025-01-17 14:30 UTC"


@pytest.mark.parametrize("value", [None, float("nan"), float("inf")])
def test_undefined_values_are_na(value):
    assert dashboard.format_percent(value) == "N/A"
    assert dashboard.format_points(value) == "N/A"
    assert dashboard.format_ratio(value) == "N/A"


# --- period ----------------------------------------------------------------- #
@pytest.mark.parametrize("period, start", [
    ("1M", "2025-02-28"), ("YTD", "2025-01-01"), ("1Y", "2024-03-31"), ("5Y", "2020-03-31"),
])
def test_preset_periods(period, start):
    assert dashboard.resolve_period(period, None, None, today=date(2025, 3, 31)) == (start, "2025-03-31")


def test_custom_period():
    assert dashboard.resolve_period("Custom", "2025-01-06", "2025-01-17") == ("2025-01-06", "2025-01-17")
    with pytest.raises(ValueError):
        dashboard.resolve_period("Custom", "2025-01-06", None)


# --- load_data -------------------------------------------------------------- #
def test_store_keeps_the_analytics_results(demo_store):
    json.dumps(demo_store)  # dcc.Store needs JSON
    expected = analyze(load_demo_prices().prices)
    assert demo_store["error"] is None
    assert demo_store["metrics"] == expected.metrics
    series = dashboard.read_series(demo_store)
    assert list(series.columns) == list(expected.time_series.columns)
    assert list(series.index) == list(expected.time_series.index)
    assert series["instrument_close"].tolist() == expected.time_series["instrument_close"].tolist()


def test_arguments_sent_to_the_other_modules(monkeypatch):
    calls = {}

    def spy_prices(tickers, start, end, provider="auto"):
        calls["prices"] = (tickers, start, end, provider)
        return load_demo_prices()

    def spy_analyze(prices, instrument, benchmark, annual_risk_free_rate):
        calls["analyze"] = (instrument, benchmark, annual_risk_free_rate)
        return analyze(prices, instrument, benchmark, annual_risk_free_rate)

    monkeypatch.setattr(dashboard, "get_prices", spy_prices)
    monkeypatch.setattr(dashboard, "analyze", spy_analyze)
    dashboard.load_data("Custom", "2025-01-06", "2025-01-17", "yahoo", 4)
    assert calls["prices"] == (["NVDA", "NDX"], "2025-01-06", "2025-01-17", "yahoo")
    assert calls["analyze"] == ("NVDA", "NDX", 0.04)


@pytest.mark.parametrize("error, expected", [
    (ProviderError("no connection"), "Market data unavailable. no connection"),
    (ValueError("bad dates"), "Analysis not possible. bad dates"),
    (KeyError("secret detail"), "Unexpected error. See the server log for details."),
])
def test_errors_become_messages(monkeypatch, error, expected):
    monkeypatch.setattr(dashboard, "get_prices", failing_get_prices(error))
    store = dashboard.load_data("1Y", None, None, "auto", 0)
    assert store["error"] == expected
    message, status, cards, *_ = dashboard.render(store, ["NVDA", "NDX"])
    assert expected in str(message)
    assert "Unavailable" in str(status)
    assert all(card.children[1].children == "N/A" for card in cards)


def test_period_too_short_and_missing_rate():
    too_short = dashboard.load_data("Custom", "2025-01-06", "2025-01-06", "demo", 0)
    assert "two common trading dates" in too_short["error"]
    assert "risk-free" in dashboard.load_data("1Y", None, None, "demo", None)["error"]


# --- render ----------------------------------------------------------------- #
def test_render_cards_and_charts(demo_store):
    _, _, cards, _, base100, nvda, ndx, returns, drawdown, table = dashboard.render(demo_store, ["NVDA", "NDX"])
    assert [card.children[0].children for card in cards] == [
        "Performance", "Volatility (annualized)", "Max drawdown", "Sharpe ratio", "Beta", "Correlation"]
    assert cards[0].children[1].children == "+8.00%"  # fixture: 100 -> 108
    assert [trace.name for trace in base100.data] == ["NVIDIA (NVDA)", "NASDAQ-100 (NDX)"]
    assert [trace.y[0] for trace in base100.data] == [100, 100]
    assert len(nvda.data) == len(ndx.data) == 1
    assert len(returns.data) == len(drawdown.data) == 2
    assert "2025-01-17" in str(table)


def test_instrument_selection_keeps_colours(demo_store):
    both = dashboard.render(demo_store, ["NVDA", "NDX"])[4]
    only_ndx = dashboard.render(demo_store, ["NDX"])
    assert [trace.name for trace in only_ndx[4].data] == ["NASDAQ-100 (NDX)"]
    assert only_ndx[4].data[0].line.color == both.data[1].line.color
    assert len(only_ndx[5].data) == 0  # NVDA price chart
    assert all(len(figure.data) == 0 for figure in dashboard.render(demo_store, [])[4:9])


def test_demo_data_is_always_labelled(demo_store):
    message, status, _, _, *figures, _ = dashboard.render(demo_store, ["NVDA", "NDX"])
    assert "not market data" in str(message)
    assert "synthetic" in str(status)
    for figure in figures:
        assert "SYNTHETIC DATA" in [note.text for note in figure.layout.annotations]


@pytest.mark.parametrize("source, warning, text, css_class", [
    ("yahoo", None, "Downloaded", "status-ok"),
    ("yahoo (cache)", None, "Recent cached data", "status-ok"),
    ("cache (yahoo)", "Live data unavailable", "Old cached data", "status-warning"),
])
def test_source_and_cache_indicators(monkeypatch, source, warning, text, css_class):
    monkeypatch.setattr(dashboard, "get_prices", fake_get_prices(source, warning))
    store = dashboard.load_data("1Y", None, None, "auto", 0)
    message, status, *_ , figure, _ = dashboard.render(store, ["NVDA", "NDX"])
    assert text in status[0].children and css_class in status[0].className
    assert source in str(status) and "2025-01-17 14:30 UTC" in str(status)
    assert (message is None) if warning is None else (warning in str(message))
    assert "SYNTHETIC DATA" not in [note.text for note in figure.layout.annotations]


# --- controls --------------------------------------------------------------- #
def test_timer_and_date_picker():
    assert dashboard.set_timer(0)[1] is True
    interval, disabled = dashboard.set_timer(15)
    assert disabled is False
    assert interval > 15 * 60 * 1000  # just after the cache has expired
    assert dashboard.toggle_custom_dates("1Y") == {"display": "none"}
    assert dashboard.toggle_custom_dates("Custom") == {}


# --- whole application ------------------------------------------------------- #
def test_callbacks_through_http():
    """Same requests as the browser: checks the wiring, not only the functions."""
    client = dashboard.create_app().server.test_client()
    assert client.get("/").status_code == 200
    assert client.get("/_dash-layout").status_code == 200

    callbacks = {c["output"]: c for c in client.get("/_dash-dependencies").get_json()}

    def call(output, values):
        callback = callbacks[output]
        inputs = [{**i, "value": v} for i, v in zip(callback["inputs"], values, strict=True)]
        names = [o.rsplit(".", 1) for o in output.strip(".").split("...")]
        outputs = [{"id": i, "property": p} for i, p in names]
        response = client.post("/_dash-update-component", json={
            "output": output, "outputs": outputs if len(outputs) > 1 else outputs[0],
            "inputs": inputs, "changedPropIds": [], "state": []})
        assert response.status_code == 200
        return response.get_json()["response"]

    store = call("store.data", [*DEMO, 1, None])["store"]["data"]
    assert store["is_demo"] is True
    display = next(name for name in callbacks if "base100-chart.figure" in name)
    page = call(display, [store, ["NVDA", "NDX"]])
    assert len(page["base100-chart"]["figure"]["data"]) == 2
    assert len(page["kpis"]["children"]) == 6


def test_import_does_not_use_the_network():
    """A new Python process where any connection fails must still import the app."""
    code = ("import socket\n"
            "def refuse(*args, **kwargs): raise RuntimeError('network used at import')\n"
            "socket.socket.connect = refuse\n"
            "import market_monitor.app as a\n"
            "assert a.server is a.app.server\n")
    subprocess.run([sys.executable, "-c", code], check=True, timeout=120)

@pytest.mark.parametrize("empty_store", [None, {}])
def test_initial_render_waits_for_data(empty_store):
    """Selecting instruments during the initial load must not produce HTTP 500."""
    client = dashboard.create_app().server.test_client()
    callbacks = {c["output"]: c for c in client.get("/_dash-dependencies").get_json()}
    output = next(name for name in callbacks if "base100-chart.figure" in name)
    callback = callbacks[output]
    inputs = [
        {**entry, "value": value}
        for entry, value in zip(callback["inputs"], [empty_store, ["NDX"]], strict=True)
    ]
    outputs = [
        {"id": component, "property": prop}
        for component, prop in (name.rsplit(".", 1) for name in output.strip(".").split("..."))
    ]
    response = client.post("/_dash-update-component", json={
        "output": output, "outputs": outputs, "inputs": inputs,
        "changedPropIds": ["tickers.value"], "state": [],
    })
    assert response.status_code == 204
