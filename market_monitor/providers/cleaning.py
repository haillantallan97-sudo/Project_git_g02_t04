"""Cleaning, validation and coverage checks of price data.

No observation is ever invented: invalid rows are removed, missing days stay
missing. Aligning NVDA and NDX on common dates is done by the analytics
module (inner join), as agreed in docs/INTERFACES.md.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from .base import COLUMNS, ProviderError


class DataValidationError(ProviderError):
    """The data does not follow the canonical format."""


def clean_prices(raw: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Turn a provider's raw table into the canonical format (date, ticker, close).

    ``raw`` needs a ``close`` column (any case) and dates either in a
    ``date`` column or in the index. Steps:

    1. dates converted to timezone-naive days (time zone and time removed)
    2. rows with no date, no price, a non-finite price or a price <= 0 removed
    3. duplicated dates removed (the last value is kept)
    4. sorted by date

    Raises ``DataValidationError`` if nothing usable is left.
    """
    if raw is None or raw.empty:
        raise DataValidationError(f"{ticker}: no data")

    df = raw.copy()
    df.columns = [str(c).lower() for c in df.columns]
    if "date" not in df.columns:
        df = df.rename_axis("date").reset_index()
    if "close" not in df.columns:
        raise DataValidationError(f"{ticker}: no 'close' column")

    dates = pd.to_datetime(df["date"], errors="coerce", utc=True)
    df["date"] = dates.dt.tz_localize(None).dt.normalize().astype("datetime64[ns]")
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df[df["date"].notna() & np.isfinite(df["close"]) & (df["close"] > 0)]

    df["ticker"] = ticker
    df = df.drop_duplicates(subset="date", keep="last").sort_values("date")
    df = df[COLUMNS].astype({"close": float}).reset_index(drop=True)

    if df.empty:
        raise DataValidationError(f"{ticker}: no valid price after cleaning")
    return df


def validate_prices(df: pd.DataFrame) -> None:
    """Check the canonical format; raise ``DataValidationError`` if it is not met."""
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise DataValidationError(f"missing columns: {missing}")
    if df.empty:
        raise DataValidationError("empty table")
    if not pd.api.types.is_datetime64_any_dtype(df["date"]) or getattr(df["date"].dt, "tz", None) is not None:
        raise DataValidationError("'date' must be timezone-naive dates")
    close = pd.to_numeric(df["close"], errors="coerce")
    if not np.isfinite(close).all() or (close <= 0).any():
        raise DataValidationError("'close' must be finite and strictly positive")
    if df.duplicated(subset=["date", "ticker"]).any():
        raise DataValidationError("duplicated (date, ticker) rows")


def sort_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Sort by date then ticker, as required by the shared interface."""
    return df.sort_values(["date", "ticker"]).reset_index(drop=True)


def coverage_warning(df: pd.DataFrame, tickers: list[str], start: date, end: date) -> str | None:
    """Describe incomplete coverage in plain words, or return None if coverage looks complete.

    Reported cases: a ticker with no data, a ticker whose data starts more
    than 7 days after ``start`` or stops more than 7 days before ``end``,
    and tickers with a different number of trading days.
    """
    problems = []
    counts = {}
    for t in tickers:
        dates = df.loc[df["ticker"] == t, "date"]
        if dates.empty:
            problems.append(f"{t}: no data")
            continue
        counts[t] = len(dates)
        if (dates.min() - pd.Timestamp(start)).days > 7:
            problems.append(f"{t}: data starts on {dates.min():%Y-%m-%d}")
        if (pd.Timestamp(end) - dates.max()).days > 7:
            problems.append(f"{t}: data ends on {dates.max():%Y-%m-%d}")
    if len(set(counts.values())) > 1:
        problems.append("different number of days: " + ", ".join(f"{t}={n}" for t, n in counts.items()))
    return "Incomplete coverage - " + "; ".join(problems) if problems else None
