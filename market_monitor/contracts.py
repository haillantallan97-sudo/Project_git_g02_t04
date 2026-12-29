"""Shared interface types used by data, analytics and presentation modules."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

INSTRUMENT = "NVDA"
BENCHMARK = "NDX"

@dataclass
class PriceData:
    """Canonical long-format observations and truthful provenance."""
    prices: pd.DataFrame
    source: str
    as_of: str | None = None
    is_demo: bool = False
    warning: str | None = None

@dataclass
class AnalysisResult:
    """Aligned daily series and financial metrics in decimal units."""
    time_series: pd.DataFrame
    metrics: dict[str, float | None]
