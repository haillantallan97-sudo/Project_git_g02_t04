"""Mapping between internal tickers and provider symbols.

    internal   Yahoo Finance   Bloomberg
    NVDA       NVDA            NVDA US Equity
    NDX        ^NDX            NDX Index

The rest of the project only uses internal tickers; the providers translate.
"""

from __future__ import annotations

from ..contracts import BENCHMARK, INSTRUMENT

#: Internal ticker -> symbol used by each provider.
SYMBOLS = {
    INSTRUMENT: {"name": "NVIDIA", "yahoo": "NVDA", "bloomberg": "NVDA US Equity"},
    BENCHMARK: {"name": "NASDAQ-100", "yahoo": "^NDX", "bloomberg": "NDX Index"},
}

#: Other accepted spellings -> internal ticker.
ALIASES = {
    "^NDX": BENCHMARK,
    "NDX INDEX": BENCHMARK,
    "NASDAQ100": BENCHMARK,
    "NASDAQ-100": BENCHMARK,
    "NVDA US EQUITY": INSTRUMENT,
    "NVIDIA": INSTRUMENT,
}


def normalize_ticker(ticker: str) -> str:
    """Internal ticker for any accepted spelling.

    >>> normalize_ticker(" ^ndx ")
    'NDX'
    >>> normalize_ticker("nvda")
    'NVDA'
    """
    if not isinstance(ticker, str) or not ticker.strip():
        raise ValueError("ticker must be a non-empty string")
    key = ticker.strip().upper()
    key = ALIASES.get(key, key)
    if key not in SYMBOLS:
        raise ValueError(f"unknown ticker {ticker!r}; supported: {sorted(SYMBOLS)}")
    return key


def to_yahoo(ticker: str) -> str:
    """Yahoo Finance symbol ("NDX" -> "^NDX")."""
    return SYMBOLS[normalize_ticker(ticker)]["yahoo"]


def to_bloomberg(ticker: str) -> str:
    """Bloomberg security ("NVDA" -> "NVDA US Equity", "NDX" -> "NDX Index")."""
    return SYMBOLS[normalize_ticker(ticker)]["bloomberg"]
