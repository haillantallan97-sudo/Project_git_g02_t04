"""Financial performance and risk calculations for aligned daily prices."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .contracts import AnalysisResult, BENCHMARK, INSTRUMENT


def _aligned_prices(
    prices: pd.DataFrame, instrument: str, benchmark: str
) -> pd.DataFrame:
    """Validate the observations and retain only common trading dates."""
    required = {"date", "ticker", "close"}
    if not required.issubset(prices.columns):
        raise ValueError("Prices must contain date, ticker and close columns.")
    if instrument == benchmark:
        raise ValueError("Instrument and benchmark must be different.")

    data = prices.loc[
        prices["ticker"].isin([instrument, benchmark]), ["date", "ticker", "close"]
    ].copy()
    if data.empty:
        raise ValueError("No observations for the selected tickers.")

    data["date"] = pd.to_datetime(data["date"], errors="raise")
    data["close"] = pd.to_numeric(data["close"], errors="raise")
    if data["date"].isna().any():
        raise ValueError("Trading dates cannot be missing.")
    if not np.isfinite(data["close"]).all() or (data["close"] <= 0).any():
        raise ValueError("Close prices must be finite and strictly positive.")
    if data.duplicated(["date", "ticker"]).any():
        raise ValueError("Duplicate observations for the same date and ticker.")

    wide = data.pivot(index="date", columns="ticker", values="close").sort_index()
    if instrument not in wide.columns or benchmark not in wide.columns:
        raise ValueError("Both the instrument and its benchmark are required.")

    aligned = wide[[instrument, benchmark]].dropna().astype(float)
    if len(aligned) < 2:
        raise ValueError("At least two common trading dates are required.")

    aligned.columns = ["instrument_close", "benchmark_close"]
    aligned.index.name = "date"
    return aligned


def _sample_std(returns: pd.Series) -> float | None:
    if len(returns) < 2:
        return None
    return float(returns.std(ddof=1))


def _annualized_volatility(returns: pd.Series, trading_days: int) -> float | None:
    sigma = _sample_std(returns)
    if sigma is None:
        return None
    return sigma * math.sqrt(trading_days)


def _sharpe(
    returns: pd.Series, daily_risk_free_rate: float, trading_days: int
) -> float | None:
    sigma = _sample_std(returns)
    if sigma is None or sigma <= 1e-12:
        return None
    mean_excess_return = float(returns.mean()) - daily_risk_free_rate
    return math.sqrt(trading_days) * mean_excess_return / sigma


def _correlation_and_beta(
    instrument_returns: pd.Series, benchmark_returns: pd.Series
) -> tuple[float | None, float | None]:
    sigma_i = _sample_std(instrument_returns)
    sigma_b = _sample_std(benchmark_returns)

    if sigma_b is None or sigma_b <= 1e-12:
        return None, None
    covariance = float(instrument_returns.cov(benchmark_returns, ddof=1))
    beta = covariance / (sigma_b ** 2)
    if sigma_i is None or sigma_i <= 1e-12:
        return None, beta
    correlation = covariance / (sigma_i * sigma_b)
    return max(-1.0, min(1.0, correlation)), beta


def analyze(
    prices: pd.DataFrame,
    instrument: str = INSTRUMENT,
    benchmark: str = BENCHMARK,
    annual_risk_free_rate: float = 0.0,
    trading_days: int = 252,
) -> AnalysisResult:
    """Calculate daily performance and risk on common trading dates.

    Input prices use the canonical date, ticker and close columns.
    Returns, volatility and drawdown use decimal units. Sharpe is annualized;
    beta and correlation use paired daily returns. Risk metrics that cannot
    be estimated from the selected sample are returned as None.
    """
    if not isinstance(trading_days, int) or trading_days <= 0:
        raise ValueError("trading_days must be a positive integer.")
    if not math.isfinite(annual_risk_free_rate) or annual_risk_free_rate <= -1:
        raise ValueError("annual_risk_free_rate must be finite and greater than -1.")

    series = _aligned_prices(prices, instrument, benchmark)
    for name in ("instrument", "benchmark"):
        close = series[f"{name}_close"]
        series[f"{name}_return"] = close / close.shift(1) - 1
        series[f"{name}_base100"] = close / close.iloc[0] * 100
        series[f"{name}_cumulative_return"] = close / close.iloc[0] - 1
        series[f"{name}_drawdown"] = close / close.cummax() - 1

    paired = series[["instrument_return", "benchmark_return"]].dropna()
    instrument_returns = paired["instrument_return"]
    benchmark_returns = paired["benchmark_return"]
    correlation, beta = _correlation_and_beta(instrument_returns, benchmark_returns)
    daily_risk_free_rate = (1 + annual_risk_free_rate) ** (1 / trading_days) - 1

    metrics: dict[str, float | None] = {}
    for name, returns in (
        ("instrument", instrument_returns),
        ("benchmark", benchmark_returns),
    ):
        metrics[f"{name}_total_return"] = float(
            series[f"{name}_cumulative_return"].iloc[-1]
        )
        metrics[f"{name}_annualized_volatility"] = _annualized_volatility(
            returns, trading_days
        )
        metrics[f"{name}_max_drawdown"] = float(series[f"{name}_drawdown"].min())
        metrics[f"{name}_sharpe"] = _sharpe(
            returns, daily_risk_free_rate, trading_days
        )

    metrics["relative_performance"] = float(
        series["instrument_cumulative_return"].iloc[-1]
        - series["benchmark_cumulative_return"].iloc[-1]
    )
    metrics["correlation"] = correlation
    metrics["beta"] = beta

    columns = [
        "instrument_close", "benchmark_close",
        "instrument_return", "benchmark_return",
        "instrument_base100", "benchmark_base100",
        "instrument_cumulative_return", "benchmark_cumulative_return",
        "instrument_drawdown", "benchmark_drawdown",
    ]
    return AnalysisResult(time_series=series[columns], metrics=metrics)
