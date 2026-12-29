"""Local cache of real market data, as CSV files in ``data/cache/`` (git-ignored).

Two uses:
- avoid downloading the same history again at every dashboard refresh:
  an entry younger than ``ttl_seconds`` is "fresh" and reused directly;
- backup: if every live provider fails, the most recent validated entry for
  the same tickers is returned, with a warning and its original timestamp.

Each entry is two files: ``<key>.csv`` (canonical prices) and ``<key>.json``
(tickers, period, source, as_of). Only real provider data is cached, never
demo data.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from .base import ProviderError
from .cleaning import sort_prices, validate_prices


@dataclass
class CacheEntry:
    prices: pd.DataFrame
    source: str  # provider that produced the data, e.g. "yahoo"
    as_of: str  # ISO time the data was downloaded


class PriceCache:
    def __init__(self, directory: str | Path, ttl_seconds: float = 900):
        self.directory = Path(directory)
        self.ttl_seconds = ttl_seconds

    def save(self, tickers: list[str], start: date, end: date, prices: pd.DataFrame, source: str) -> str:
        """Store ``prices``; return the ``as_of`` timestamp. Disk errors are ignored."""
        as_of = datetime.now(timezone.utc).isoformat(timespec="seconds")
        key = self._key(tickers, start, end)
        meta = {"tickers": sorted(tickers), "start": str(start), "end": str(end), "source": source, "as_of": as_of}
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            prices.to_csv(self.directory / f"{key}.csv", index=False)
            (self.directory / f"{key}.json").write_text(json.dumps(meta), encoding="utf-8")
        except OSError:
            pass  # read-only disk: the app still works, without cache
        return as_of

    def load_fresh(self, tickers: list[str], start: date, end: date) -> CacheEntry | None:
        """Entry for exactly this request, if younger than ``ttl_seconds``."""
        meta_path = self.directory / f"{self._key(tickers, start, end)}.json"
        if not meta_path.exists() or time.time() - meta_path.stat().st_mtime >= self.ttl_seconds:
            return None
        return self._read(meta_path)

    def load_fallback(self, tickers: list[str], start: date, end: date, source: str | None = None) -> CacheEntry | None:
        """Most recent valid entry for the same tickers, restricted to [start, end].

        ``source`` limits the search to one provider (e.g. "yahoo").
        """
        candidates = []
        for meta_path in self.directory.glob("*.json"):
            entry = self._read(meta_path)
            if entry is None or sorted(entry.prices["ticker"].unique()) != sorted(tickers):
                continue
            if source is not None and entry.source != source:
                continue
            in_period = entry.prices[(entry.prices["date"] >= pd.Timestamp(start))
                                     & (entry.prices["date"] <= pd.Timestamp(end))]
            if set(in_period["ticker"]) == set(tickers):
                candidates.append(CacheEntry(in_period.reset_index(drop=True), entry.source, entry.as_of))
        return max(candidates, key=lambda e: e.as_of, default=None)

    # --- internal helpers ------------------------------------------------- #
    @staticmethod
    def _key(tickers: list[str], start: date, end: date) -> str:
        return f"{'-'.join(sorted(tickers))}_{start:%Y%m%d}_{end:%Y%m%d}"

    @staticmethod
    def _read(meta_path: Path) -> CacheEntry | None:
        """Read and validate one entry; a missing or corrupted entry gives None."""
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            prices = pd.read_csv(meta_path.with_suffix(".csv"), parse_dates=["date"], dtype={"ticker": str})
            validate_prices(prices)
            return CacheEntry(sort_prices(prices), meta["source"], meta["as_of"])
        except (OSError, ValueError, KeyError, ProviderError):
            return None
