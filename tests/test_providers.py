"""Unit tests of the data layer. No network: Yahoo and Bloomberg are replaced by
fake objects, and the cache writes into a temporary folder, so the results are
the same on every machine and in the CI."""

import json
import sys
from datetime import date

import numpy as np
import pandas as pd
import pytest

from market_monitor.contracts import PriceData
from market_monitor.providers import service
from market_monitor.providers.base import COLUMNS, DataProvider, ProviderError
from market_monitor.providers.bloomberg import BloombergProvider
from market_monitor.providers.cache import PriceCache
from market_monitor.providers.cleaning import (
    DataValidationError,
    clean_prices,
    coverage_warning,
    sort_prices,
    validate_prices,
)
from market_monitor.providers.service import get_prices
from market_monitor.providers.tickers import normalize_ticker, to_bloomberg, to_yahoo
from market_monitor.providers.yahoo import YahooProvider

START, END = date(2025, 1, 6), date(2025, 1, 17)
DAYS = pd.bdate_range(START, END)


# --------------------------------------------------------------------------- #
# Fake providers
# --------------------------------------------------------------------------- #
class FakeProvider(DataProvider):
    """Returns simple increasing prices and counts its calls."""

    name = "fake"
    calls = 0

    def get_history(self, ticker, start, end):
        type(self).calls += 1
        days = pd.bdate_range(start, end)
        base = 100.0 if ticker == "NVDA" else 20_000.0
        return clean_prices(pd.DataFrame({"date": days, "close": base + np.arange(len(days))}), ticker)


class DownProvider(DataProvider):
    name = "down"

    def get_history(self, ticker, start, end):
        raise ProviderError("service down")


@pytest.fixture
def cache(tmp_path):
    return PriceCache(tmp_path, ttl_seconds=3600)


@pytest.fixture
def providers(monkeypatch):
    """Replace the live providers by fakes; returns a helper to choose them."""

    def use(**classes):
        FakeProvider.calls = 0
        monkeypatch.setattr(service, "PROVIDERS", classes)

    return use


def table(ticker, dates, closes):
    return pd.DataFrame({"date": pd.to_datetime(dates), "ticker": ticker, "close": closes})


# --------------------------------------------------------------------------- #
# Tickers
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "raw, expected",
    [("NVDA", "NVDA"), (" nvda ", "NVDA"), ("NDX", "NDX"), ("^NDX", "NDX"), ("nasdaq-100", "NDX"),
     ("NDX Index", "NDX"), ("NVDA US Equity", "NVDA")],
)
def test_normalize_ticker(raw, expected):
    assert normalize_ticker(raw) == expected


@pytest.mark.parametrize("bad", ["", "   ", "AAPL", None])
def test_normalize_ticker_rejects_unknown(bad):
    with pytest.raises(ValueError):
        normalize_ticker(bad)


def test_provider_symbols():
    assert to_yahoo("NVDA") == "NVDA" and to_yahoo("NDX") == "^NDX"
    assert to_bloomberg("NVDA") == "NVDA US Equity" and to_bloomberg("NDX") == "NDX Index"


# --------------------------------------------------------------------------- #
# Cleaning and validation
# --------------------------------------------------------------------------- #
def test_clean_prices_from_yahoo_like_table():
    idx = pd.DatetimeIndex(["2025-01-07", "2025-01-06"], tz="America/New_York")
    raw = pd.DataFrame({"Close": [11.0, 10.0], "Volume": [200, 100]}, index=idx)
    df = clean_prices(raw, "NVDA")
    assert list(df.columns) == COLUMNS
    assert df["date"].tolist() == [pd.Timestamp("2025-01-06"), pd.Timestamp("2025-01-07")]
    assert df["date"].dtype == "datetime64[ns]" and df["date"].dt.tz is None
    assert df["close"].tolist() == [10.0, 11.0] and (df["ticker"] == "NVDA").all()


def test_clean_prices_removes_invalid_rows():
    raw = pd.DataFrame({
        "date": ["2025-01-06", "2025-01-07", "2025-01-07", "2025-01-08", "2025-01-09", "2025-01-10", None],
        "close": [10.0, 11.0, 12.0, None, -1.0, np.inf, 13.0],
    })
    df = clean_prices(raw, "NDX")
    # duplicate keeps the last value; missing, negative, infinite price and missing date removed
    assert df["date"].tolist() == [pd.Timestamp("2025-01-06"), pd.Timestamp("2025-01-07")]
    assert df["close"].tolist() == [10.0, 12.0]


def test_clean_prices_does_not_invent_missing_days():
    df = clean_prices(pd.DataFrame({"date": ["2025-01-06", "2025-01-10"], "close": [1.0, 2.0]}), "NVDA")
    assert len(df) == 2


@pytest.mark.parametrize(
    "raw",
    [pd.DataFrame(), pd.DataFrame({"date": ["2025-01-06"], "price": [1.0]}),
     pd.DataFrame({"date": ["2025-01-06"], "close": [0.0]})],
)
def test_clean_prices_rejects_unusable_tables(raw):
    with pytest.raises(DataValidationError):
        clean_prices(raw, "NVDA")


def test_validate_prices():
    good = table("NVDA", ["2025-01-06", "2025-01-07"], [1.0, 2.0])
    validate_prices(good)
    with pytest.raises(DataValidationError):
        validate_prices(good.drop(columns="ticker"))
    with pytest.raises(DataValidationError):
        validate_prices(table("NVDA", ["2025-01-06", "2025-01-06"], [1.0, 2.0]))
    with pytest.raises(DataValidationError):
        validate_prices(table("NVDA", ["2025-01-06"], [np.nan]))


def test_sort_prices_by_date_then_ticker():
    df = pd.concat([table("NVDA", ["2025-01-07", "2025-01-06"], [2.0, 1.0]),
                    table("NDX", ["2025-01-06", "2025-01-07"], [10.0, 11.0])])
    out = sort_prices(df)
    pairs = list(zip(out["date"].dt.day, out["ticker"], strict=True))
    assert pairs == [(6, "NDX"), (6, "NVDA"), (7, "NDX"), (7, "NVDA")]


def test_coverage_warning():
    full = pd.concat([table("NVDA", DAYS, 1.0), table("NDX", DAYS, 2.0)])
    assert coverage_warning(full, ["NVDA", "NDX"], START, END) is None
    short = pd.concat([table("NVDA", DAYS, 1.0), table("NDX", DAYS[:3], 2.0)])
    assert "NDX: data ends on" in coverage_warning(short, ["NVDA", "NDX"], START, END)
    assert "NDX: no data" in coverage_warning(table("NVDA", DAYS, 1.0), ["NVDA", "NDX"], START, END)


# --------------------------------------------------------------------------- #
# Yahoo and Bloomberg providers (without network)
# --------------------------------------------------------------------------- #
def test_yahoo_maps_ticker_and_cleans(monkeypatch):
    seen = {}

    def fake_download(self, symbol, start, end):
        seen["symbol"] = symbol
        return pd.DataFrame({"close": [10.0, 11.0]}, index=pd.DatetimeIndex(["2025-01-06", "2025-01-07"]))

    monkeypatch.setattr(YahooProvider, "_download", fake_download)
    df = YahooProvider().get_history("NDX", START, END)
    assert seen["symbol"] == "^NDX"
    assert df["ticker"].tolist() == ["NDX", "NDX"]


def test_yahoo_handles_multiindex_columns(monkeypatch):
    import yfinance

    cols = pd.MultiIndex.from_product([["Close", "Volume"], ["^NDX"]])
    raw = pd.DataFrame([[10.0, 1], [11.0, 2]], index=pd.DatetimeIndex(["2025-01-06", "2025-01-07"]), columns=cols)
    monkeypatch.setattr(yfinance, "download", lambda *a, **k: raw)
    assert YahooProvider().get_history("NDX", START, END)["close"].tolist() == [10.0, 11.0]


def test_yahoo_errors_become_provider_errors(monkeypatch):
    import yfinance

    def broken(*args, **kwargs):
        raise ConnectionError("no internet")

    monkeypatch.setattr(yfinance, "download", broken)
    with pytest.raises(ProviderError, match="no internet"):
        YahooProvider().get_history("NVDA", START, END)


def test_yahoo_empty_answer(monkeypatch):
    import yfinance

    monkeypatch.setattr(yfinance, "download", lambda *a, **k: pd.DataFrame())
    with pytest.raises(ProviderError, match="no data"):
        YahooProvider().get_history("NVDA", START, END)


def test_bloomberg_without_sdk_raises_provider_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "blpapi", None)  # makes "import blpapi" fail
    with pytest.raises(ProviderError, match="blpapi"):
        BloombergProvider().get_history("NVDA", START, END)


def test_bloomberg_rows_to_canonical_format(monkeypatch):
    seen = {}

    def fake_request(self, security, start, end):
        seen["security"] = security
        return [{"date": date(2025, 1, 7), "close": 48.0}, {"date": date(2025, 1, 6), "close": None}]

    monkeypatch.setattr(BloombergProvider, "_request", fake_request)
    df = BloombergProvider().get_history("NVDA", START, END)
    assert seen["security"] == "NVDA US Equity"
    assert df["close"].tolist() == [48.0] and df["ticker"].tolist() == ["NVDA"]


# --------------------------------------------------------------------------- #
# Cache
# --------------------------------------------------------------------------- #
def test_cache_save_and_load_fresh(cache):
    prices = pd.concat([table("NDX", DAYS, 2.0), table("NVDA", DAYS, 1.0)])
    as_of = cache.save(["NVDA", "NDX"], START, END, prices, "yahoo")
    entry = cache.load_fresh(["NDX", "NVDA"], START, END)  # ticker order does not matter
    assert entry.source == "yahoo" and entry.as_of == as_of
    validate_prices(entry.prices)


def test_cache_entry_expires(tmp_path):
    expired = PriceCache(tmp_path, ttl_seconds=0)
    expired.save(["NVDA"], START, END, table("NVDA", DAYS, 1.0), "yahoo")
    assert expired.load_fresh(["NVDA"], START, END) is None


def test_cache_ignores_corrupted_entry(cache):
    cache.save(["NVDA"], START, END, table("NVDA", DAYS, 1.0), "yahoo")
    next(cache.directory.glob("*.csv")).write_text("garbage")
    assert cache.load_fresh(["NVDA"], START, END) is None


def test_cache_fallback_uses_most_recent_overlapping_entry(cache):
    cache.save(["NVDA"], START, END, table("NVDA", DAYS, 1.0), "yahoo")
    meta = next(cache.directory.glob("*.json"))
    data = json.loads(meta.read_text())
    data["as_of"] = "2000-01-01T00:00:00+00:00"  # make the first entry older
    meta.write_text(json.dumps(data))
    cache.save(["NVDA"], START, date(2025, 1, 10), table("NVDA", DAYS[:5], 5.0), "yahoo")

    entry = cache.load_fallback(["NVDA"], date(2025, 1, 8), date(2025, 1, 31))
    assert entry.prices["close"].unique().tolist() == [5.0]  # newest entry wins
    assert entry.prices["date"].min() == pd.Timestamp("2025-01-08")  # restricted to the period
    assert cache.load_fallback(["NVDA"], START, END, source="bloomberg") is None
    assert cache.load_fallback(["NDX"], START, END) is None


# --------------------------------------------------------------------------- #
# get_prices: the function used by the other modules
# --------------------------------------------------------------------------- #
def test_get_prices_contract(providers, cache):
    providers(yahoo=FakeProvider)
    result = get_prices(["NVDA", "NDX"], "2025-01-06", "2025-01-17", cache=cache)
    assert isinstance(result, PriceData)
    assert result.source == "yahoo" and result.is_demo is False and result.as_of
    assert result.warning is None
    df = result.prices
    assert list(df.columns) == COLUMNS
    assert set(df["ticker"]) == {"NVDA", "NDX"}
    assert df.equals(sort_prices(df))  # sorted by date then ticker
    validate_prices(df)


def test_get_prices_uses_fresh_cache(providers, cache):
    providers(yahoo=FakeProvider)
    get_prices(["NVDA", "NDX"], START, END, cache=cache)
    result = get_prices(["NVDA", "NDX"], START, END, cache=cache)
    assert FakeProvider.calls == 2  # one per ticker, first call only
    assert result.source == "yahoo (cache)"


def test_get_prices_auto_falls_back_to_next_provider(providers, cache):
    providers(bloomberg=DownProvider, yahoo=FakeProvider)
    assert get_prices(["NVDA", "NDX"], START, END, cache=cache).source == "yahoo"


def test_get_prices_falls_back_to_stale_cache_with_warning(providers, tmp_path):
    providers(yahoo=FakeProvider)
    get_prices(["NVDA", "NDX"], START, END, cache=PriceCache(tmp_path, ttl_seconds=3600))
    providers(yahoo=DownProvider)
    result = get_prices(["NVDA", "NDX"], START, END, cache=PriceCache(tmp_path, ttl_seconds=0))
    assert result.source == "cache (yahoo)" and result.is_demo is False
    assert "Live data unavailable" in result.warning


def test_get_prices_never_substitutes_demo_data(providers, cache):
    providers(bloomberg=DownProvider, yahoo=DownProvider)
    with pytest.raises(ProviderError, match="No usable market data"):
        get_prices(["NVDA", "NDX"], START, END, cache=cache)


def test_get_prices_single_provider(providers, cache):
    providers(bloomberg=DownProvider, yahoo=FakeProvider)
    with pytest.raises(ProviderError, match="bloomberg"):
        get_prices("NVDA", START, END, provider="bloomberg", cache=cache)


def test_get_prices_demo_mode_is_explicit():
    result = get_prices(["NVDA", "NDX"], "2025-01-01", "2025-12-31", provider="demo")
    assert result.is_demo is True and result.source == "synthetic demo"
    assert "Synthetic" in result.warning
    assert set(result.prices["ticker"]) == {"NVDA", "NDX"}


def test_get_prices_demo_outside_fixture_period_says_so():
    result = get_prices("NVDA", "2030-01-01", "2030-02-01", provider="demo")
    assert "only covers" in result.warning and not result.prices.empty


@pytest.mark.parametrize(
    "kwargs",
    [{"start": "2025-02-01", "end": "2025-01-01"}, {"start": "01/02/2025", "end": "2025-03-01"},
     {"start": None, "end": "2025-01-01"}, {"start": START, "end": END, "provider": "nope"},
     {"tickers": [], "start": START, "end": END}, {"tickers": ["AAPL"], "start": START, "end": END}],
)
def test_get_prices_rejects_invalid_arguments(kwargs, cache):
    kwargs.setdefault("tickers", ["NVDA"])
    with pytest.raises(ValueError):
        get_prices(cache=cache, **kwargs)


def test_import_does_not_contact_network():
    # yfinance must only be imported inside YahooProvider._download.
    import importlib

    sys.modules.pop("market_monitor.providers.yahoo", None)
    yf = sys.modules.pop("yfinance", None)
    try:
        importlib.import_module("market_monitor.providers.yahoo")
        assert "yfinance" not in sys.modules
    finally:
        if yf is not None:
            sys.modules["yfinance"] = yf
