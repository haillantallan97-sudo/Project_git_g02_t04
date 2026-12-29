"""Common interface of the market data providers.

Every provider (Yahoo Finance, Bloomberg) returns the SAME structure, the
canonical long format defined in docs/INTERFACES.md::

         date        ticker   close
    0    2025-01-02  NVDA     138.31
    1    2025-01-03  NVDA     144.47

- ``date``   : timezone-naive pandas datetime64[ns], one row per trading day
- ``ticker`` : internal ticker ("NVDA", "NDX"), never the provider symbol
- ``close``  : finite, strictly positive float (USD or index points)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date

import pandas as pd

#: Columns of the canonical format, in this order.
COLUMNS = ["date", "ticker", "close"]


class ProviderError(RuntimeError):
    """Market data cannot be obtained (no connection, unknown ticker, no data...)."""


class DataProvider(ABC):
    """Interface that every market data source implements."""

    #: Short name, reported as the data source ("yahoo", "bloomberg").
    name: str = "base"

    @abstractmethod
    def get_history(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """Daily closes of one internal ``ticker`` from ``start`` to ``end`` (both included).

        Returns a cleaned DataFrame in the canonical format (see ``COLUMNS``),
        sorted by date and never empty. Raises ``ProviderError`` on failure.
        """
