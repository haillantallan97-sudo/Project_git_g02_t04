# Financial analytics

The comparison uses NVIDIA (NVDA) and the NASDAQ-100 (NDX). Both series are aligned to the same dates before any calculation. The prices and benchmark should use the provider's documented price convention; adjusted close does not necessarily produce a fully comparable total-return index. The analysis is a price-based comparison and does not model transaction costs, dividends beyond the selected price convention, financing or currency effects.

## Formulas

Let P(t) be the closing price on the t-th common observation and N = 252 be the default number of trading days per year.

| Measure | Formula / method |
|---|---|
| Simple return | r(t) = P(t) / P(t-1) - 1 |
| Base 100 | B(t) = 100 × P(t) / P(0) |
| Cumulative return | R(t) = P(t) / P(0) - 1 |
| Relative performance | R(NVDA) - R(NDX), in percentage points when formatted as % |
| Annualized volatility | sample standard deviation of daily returns × sqrt(N) |
| Drawdown | P(t) / max(P(0), ..., P(t)) - 1 |
| Maximum drawdown | minimum drawdown over the period (negative or zero) |
| Annualized Sharpe ratio | sqrt(N) × (mean daily return - daily risk-free rate) / sample standard deviation |
| Daily risk-free rate | (1 + annual risk-free rate)^(1/N) - 1 |
| Correlation | sample covariance / (sample standard deviation of NVDA × sample standard deviation of NDX) |
| Beta to the index | sample covariance of paired returns / sample variance of index returns |

All intermediate return measures are expressed as decimals. A value of 0.05 means 5%. The first daily return is undefined because no preceding price is available. Sample risk measures use at least two valid returns; the sample variance and covariance use the n-1 denominator. When standard deviation is zero or an estimate is undefined, Sharpe/correlation/beta return None where appropriate. Volatility can legitimately equal zero.

The first-to-last return is based on the selected period, not annualized. Sharpe uses a configurable annual risk-free rate, zero by default; the time scaling is a conventional approximation that assumes comparable daily observations. If common dates have gaps, a return covers the gap between consecutive common observations; no missing prices are invented.

## Example

If NVDA increases from 100 to 110 and the index increases from 200 to 210, their cumulative returns are 10% and 5%. The base-100 values are 110 and 105. The relative performance is +5 percentage points.

If NVDA then falls from 110 to 99, its drawdown from the observed peak is 99/110 - 1 = -10%.

## Reproducible tests

Run from the root of the repository:

    python -m pytest -q tests/test_analytics.py

The tests use deterministic synthetic inputs only. They validate hand-computable returns, volatility, Sharpe, drawdown, correlation and beta, alignment, input validation, and handling of insufficient or constant return samples.
