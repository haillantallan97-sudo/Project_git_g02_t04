"""Entry point of the data layer: ``get_prices`` (see docs/INTERFACES.md and docs/DATA.md).

    from market_monitor.providers.service import get_prices

    result = get_prices(["NVDA", "NDX"], "2025-01-01", "2025-12-31")
    result.prices     # canonical long DataFrame: date, ticker, close
    result.source     # "yahoo", "bloomberg", "yahoo (cache)", "cache (yahoo)" or "synthetic demo"
    result.as_of      # when the data was downloaded (ISO, UTC)
    result.is_demo    # True only in explicit demo mode
    result.warning    # stale cache, incomplete coverage... or None

``provider`` values:
- "auto"      : Bloomberg, then Yahoo, then the last validated cached data.
                Never synthetic data: if nothing real is available, ProviderError.
- "yahoo" / "bloomberg" : only this provider (and its own cache).
- "demo"      : the synthetic fixture of market_monitor.demo, explicitly flagged.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from ..contracts import BENCHMARK, INSTRUMENT, PriceData
from ..demo import load_demo_prices
from .base import ProviderError
from .bloomberg import BloombergProvider
from .cache import PriceCache
from .cleaning import coverage_warning, sort_prices, validate_prices
from .tickers import normalize_ticker
from .yahoo import YahooProvider

#: Live providers, in the order tried by "auto".
PROVIDERS = {"bloomberg": BloombergProvider, "yahoo": YahooProvider}

DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "cache"


def default_cache() -> PriceCache:
    """Cache configured by ``MM_CACHE_DIR`` (default data/cache) and ``MM_CACHE_TTL`` (default 900 s)."""
    return PriceCache(os.getenv("MM_CACHE_DIR", DEFAULT_CACHE_DIR), float(os.getenv("MM_CACHE_TTL", "900")))


def get_prices(
    tickers=(INSTRUMENT, BENCHMARK),
    start=None,
    end=None,
    provider: str = "auto",
    *,
    cache: PriceCache | None = None,
) -> PriceData:
    """Daily closes of ``tickers`` between ``start`` and ``end`` (inclusive ISO dates).

    Raises ``ValueError`` for invalid arguments and ``ProviderError`` when no
    usable real data exists (the dashboard should show that message).
    """
    tickers = _parse_tickers(tickers)
    start, end = _parse_date(start, "start"), _parse_date(end, "end")
    if start > end:
        raise ValueError(f"start ({start}) is after end ({end})")
    provider = provider.strip().lower()

    if provider == "demo":
        return _demo_prices(tickers, start, end)
    if provider != "auto" and provider not in PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}; choose auto, demo or one of {list(PROVIDERS)}")

    cache = cache or default_cache()
    names = list(PROVIDERS) if provider == "auto" else [provider]

    # 1. fresh cache: no download needed
    fresh = cache.load_fresh(tickers, start, end)
    if fresh is not None and fresh.source in names:
        return PriceData(fresh.prices, f"{fresh.source} (cache)", fresh.as_of, False,
                         coverage_warning(fresh.prices, tickers, start, end))

    # 2. live providers, in order; one provider serves all tickers (same pricing convention)
    errors = []
    for name in names:
        try:
            frames = [PROVIDERS[name]().get_history(t, start, end) for t in tickers]
        except ProviderError as exc:
            errors.append(f"{name}: {exc}")
            continue
        prices = sort_prices(pd.concat(frames, ignore_index=True))
        validate_prices(prices)
        as_of = cache.save(tickers, start, end, prices, name)
        return PriceData(prices, name, as_of, False, coverage_warning(prices, tickers, start, end))

    # 3. every live provider failed: last validated cached data, clearly flagged
    stale = cache.load_fallback(tickers, start, end, source=None if provider == "auto" else provider)
    if stale is not None:
        warning = (f"Live data unavailable ({' | '.join(errors)}); "
                   f"showing cached {stale.source} data from {stale.as_of}.")
        coverage = coverage_warning(stale.prices, tickers, start, end)
        return PriceData(stale.prices, f"cache ({stale.source})", stale.as_of, False,
                         f"{warning} {coverage}" if coverage else warning)

    raise ProviderError("No usable market data. " + " | ".join(errors))


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _parse_tickers(tickers) -> list[str]:
    if isinstance(tickers, str):
        tickers = [tickers]
    result = list(dict.fromkeys(normalize_ticker(t) for t in tickers))  # dedupe, keep order
    if not result:
        raise ValueError("at least one ticker is required")
    return result


def _parse_date(value, label: str) -> date:
    if value is None:
        raise ValueError(f"{label} date is required")
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError(f"{label} must be an ISO date (YYYY-MM-DD), got {value!r}") from exc


def _demo_prices(tickers: list[str], start: date, end: date) -> PriceData:
    """Explicit demo mode: the synthetic fixture, never presented as market data."""
    demo = load_demo_prices()
    prices = demo.prices[demo.prices["ticker"].isin(tickers)]
    in_period = prices[(prices["date"] >= pd.Timestamp(start)) & (prices["date"] <= pd.Timestamp(end))]
    warning = demo.warning
    if in_period.empty:  # the fixture only covers a few days: show all of it, and say so
        first, last = prices["date"].min(), prices["date"].max()
        warning += f" The fixture only covers {first:%Y-%m-%d} to {last:%Y-%m-%d}; the full fixture is shown."
    else:
        prices = in_period
    return PriceData(sort_prices(prices), demo.source, None, True, warning)
