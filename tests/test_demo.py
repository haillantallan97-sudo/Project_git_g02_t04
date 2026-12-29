from market_monitor.contracts import BENCHMARK, INSTRUMENT
from market_monitor.demo import load_demo_prices

def test_demo_contract():
    result = load_demo_prices()
    data = result.prices

    assert result.is_demo is True
    assert result.source == "synthetic demo"
    assert list(data.columns) == ["date", "ticker", "close"]
    assert set(data["ticker"]) == {INSTRUMENT, BENCHMARK}
    assert (data["close"] > 0).all()
    assert not data.duplicated(["date", "ticker"]).any()
    assert data.groupby("ticker")["date"].count().nunique() == 1
