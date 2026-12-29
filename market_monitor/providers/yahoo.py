"""Yahoo Finance provider, through the ``yfinance`` library (free, needs internet).

Pricing convention: ``auto_adjust=True``, so closes are adjusted for splits
and dividends (e.g. NVIDIA's 10-for-1 split of June 2024 does not appear as
a -90% return).
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from .base import DataProvider, ProviderError
from .cleaning import clean_prices
from .tickers import normalize_ticker, to_yahoo


class YahooProvider(DataProvider):
    name = "yahoo"

    def get_history(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        ticker = normalize_ticker(ticker)
        raw = self._download(to_yahoo(ticker), start, end)
        return clean_prices(raw, ticker)

    def _download(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        """Call Yahoo; return a table indexed by date with a ``close`` column."""
        try:
            import yfinance as yf  # imported here: nothing is contacted at import time
        except ImportError as exc:
            raise ProviderError("yfinance is not installed") from exc

        try:
            raw = yf.download(
                symbol,
                start=start,
                end=end + timedelta(days=1),  # Yahoo's end date is excluded
                auto_adjust=True,
                progress=False,
                threads=False,
            )
        except Exception as exc:  # no internet, rate limit, Yahoo format change...
            raise ProviderError(f"Yahoo download failed for {symbol}: {exc}") from exc

        if raw is None or raw.empty:
            raise ProviderError(f"Yahoo returned no data for {symbol}")
        # Recent yfinance versions return two-level columns: (field, symbol).
        if isinstance(raw.columns, pd.MultiIndex):
            raw = raw.xs(symbol, axis=1, level=-1)
        return raw.rename(columns=str.lower)
