"""Explicitly synthetic prices for development and offline tests only."""
from pathlib import Path

import pandas as pd

from .contracts import PriceData

def load_demo_prices() -> PriceData:
    """Load the deterministic fixture without using the network."""
    path = Path(__file__).resolve().parents[1] / "data" / "demo" / "prices.csv"
    prices = pd.read_csv(path, parse_dates=["date"], dtype={"ticker": str, "close": float})
    prices = prices.sort_values(["date", "ticker"]).reset_index(drop=True)
    return PriceData(
        prices=prices,
        source="synthetic demo",
        is_demo=True,
        warning="Synthetic test prices; not historical or live market data.",
    )
