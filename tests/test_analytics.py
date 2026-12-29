"""Offline unit tests with small examples and hand-checkable formulas."""

import math

import pandas as pd
import pytest

from market_monitor.analytics import analyze
from market_monitor.demo import load_demo_prices


def make_prices(instrument, benchmark):
    dates = pd.date_range("2025-01-06", periods=len(instrument), freq="B")
    rows = []
    for date, p_i, p_b in zip(dates, instrument, benchmark):
        rows.extend([(date, "NVDA", p_i), (date, "NDX", p_b)])
    return pd.DataFrame(rows, columns=["date", "ticker", "close"])


def test_daily_and_cumulative_performance():
    data = make_prices([100, 110, 99, 108.9], [200, 210, 199.5, 209.475])
    result = analyze(data)
    series = result.time_series
    assert pd.isna(series["instrument_return"].iloc[0])
    assert series["instrument_return"].iloc[1:].tolist() == pytest.approx([.1, -.1, .1])
    assert series["instrument_base100"].tolist() == pytest.approx([100, 110, 99, 108.9])
    assert series["benchmark_base100"].iloc[0] == 100
    assert result.metrics["instrument_total_return"] == pytest.approx(.089)
    assert result.metrics["benchmark_total_return"] == pytest.approx(.047375)
    assert result.metrics["relative_performance"] == pytest.approx(.041625)


def test_risk_formulas():
    data = make_prices([100, 110, 99, 108.9], [200, 210, 199.5, 209.475])
    result = analyze(data)
    # Returns: instrument = [.1, -.1, .1], benchmark = half this sequence.
    mean_i = .1 / 3
    variance_i = ((.1 - mean_i)**2 + (-.1 - mean_i)**2 + (.1 - mean_i)**2) / 2
    sigma_i = math.sqrt(variance_i)
    assert result.metrics["instrument_annualized_volatility"] == pytest.approx(sigma_i * math.sqrt(252))
    assert result.metrics["benchmark_annualized_volatility"] == pytest.approx(sigma_i * math.sqrt(252) / 2)
    assert result.metrics["instrument_max_drawdown"] == pytest.approx(-.1)
    assert result.metrics["benchmark_max_drawdown"] == pytest.approx(-.05)
    assert result.metrics["instrument_sharpe"] == pytest.approx(math.sqrt(252) * mean_i / sigma_i)
    assert result.metrics["correlation"] == pytest.approx(1.0)
    assert result.metrics["beta"] == pytest.approx(2.0)


def test_annual_risk_free_rate_is_compounded():
    data = make_prices([100, 110, 99, 108.9], [200, 210, 199.5, 209.475])
    result = analyze(data, annual_risk_free_rate=.05)
    daily_rate = 1.05 ** (1 / 252) - 1
    sigma = result.metrics["instrument_annualized_volatility"] / math.sqrt(252)
    expected = math.sqrt(252) * (.1 / 3 - daily_rate) / sigma
    assert result.metrics["instrument_sharpe"] == pytest.approx(expected)


def test_only_common_dates_are_used():
    data = make_prices([100, 110, 120, 130], [200, 210, 220, 230])
    data = data.drop(index=3).sample(frac=1, random_state=10)
    result = analyze(data)
    assert len(result.time_series) == 3
    assert result.time_series.index.is_monotonic_increasing
    assert result.time_series["instrument_return"].iloc[1] == pytest.approx(.2)
    assert result.time_series["benchmark_return"].iloc[1] == pytest.approx(.1)


def test_constant_benchmark():
    result = analyze(make_prices([100, 110, 100, 105], [200, 200, 200, 200]))
    assert result.metrics["benchmark_annualized_volatility"] == 0
    assert result.metrics["benchmark_sharpe"] is None
    assert result.metrics["correlation"] is None
    assert result.metrics["beta"] is None


def test_single_return_has_no_sample_risk_estimate():
    result = analyze(make_prices([100, 103], [200, 202]))
    assert result.metrics["instrument_total_return"] == pytest.approx(.03)
    assert result.metrics["instrument_annualized_volatility"] is None
    assert result.metrics["instrument_sharpe"] is None
    assert result.metrics["correlation"] is None
    assert result.metrics["beta"] is None


@pytest.mark.parametrize("bad_price", [0, -1, float("nan"), float("inf")])
def test_invalid_close_is_rejected(bad_price):
    data = make_prices([100, 110, 105], [200, 210, 220])
    data["close"] = data["close"].astype(float)
    data.loc[0, "close"] = bad_price
    with pytest.raises(ValueError, match="strictly positive"):
        analyze(data)


def test_duplicate_is_rejected():
    data = make_prices([100, 110, 105], [200, 210, 220])
    with pytest.raises(ValueError, match="Duplicate"):
        analyze(pd.concat([data, data.iloc[:1]], ignore_index=True))


def test_missing_benchmark_is_rejected():
    data = make_prices([100, 110, 105], [200, 210, 220])
    with pytest.raises(ValueError, match="Both"):
        analyze(data[data["ticker"] == "NVDA"])


def test_demo_integration():
    result = analyze(load_demo_prices().prices)
    assert len(result.time_series) == 10
    assert result.metrics["instrument_total_return"] == pytest.approx(.08)
    assert result.metrics["benchmark_total_return"] == pytest.approx(.025)
