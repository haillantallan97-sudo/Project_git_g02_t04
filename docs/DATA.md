# Data layer — `market_monitor/providers/`

Retrieves, cleans, caches and validates the daily closes of NVIDIA (NVDA) and the
NASDAQ-100 (NDX), following [INTERFACES.md](INTERFACES.md). The analytics module and the
dashboard only call `get_prices`; they never depend on Yahoo or Bloomberg directly.

## Usage

```python
from market_monitor.providers.service import get_prices
from market_monitor.analytics import analyze

result = get_prices(["NVDA", "NDX"], "2025-01-01", "2025-12-31")   # provider="auto"
analysis = analyze(result.prices)

result.source    # "bloomberg", "yahoo", "yahoo (cache)", "cache (yahoo)" or "synthetic demo"
result.as_of     # download time, ISO 8601 UTC (None in demo mode)
result.is_demo   # True only with provider="demo"
result.warning   # stale cache, incomplete coverage, demo notice... or None
```

Errors: `ValueError` for invalid arguments (unknown ticker or provider, bad date, start after
end); `ProviderError` when no usable real data exists. The dashboard should display the message.

## Providers

| `provider` | Behaviour |
|---|---|
| `"auto"` (default) | Bloomberg, then Yahoo Finance, then the most recent validated cached data. **Never** synthetic data: if nothing real is available, `ProviderError`. |
| `"yahoo"` | Yahoo Finance only (and its own cache). |
| `"bloomberg"` | Bloomberg only (and its own cache). |
| `"demo"` | The synthetic fixture `data/demo/prices.csv`, with `is_demo=True` and a warning. |

One provider serves every ticker of a request, so NVDA and NDX always share the same pricing
convention.

## Output format

Canonical long format: columns `date`, `ticker`, `close`, sorted by date then ticker.

- `date`: timezone-naive `datetime64[ns]`, daily
- `ticker`: internal ticker (`NVDA`, `NDX`)
- `close`: finite, strictly positive float (USD / index points)

No observation is invented: invalid rows are removed and missing days stay missing. NVDA and NDX
are aligned by the analytics module (inner join on common dates). Incomplete coverage is reported
in `warning`.

## Ticker mapping (`tickers.py`)

| Internal | Yahoo Finance | Bloomberg | Also accepted |
|---|---|---|---|
| `NVDA` | `NVDA` | `NVDA US Equity` | `nvda`, `NVIDIA` |
| `NDX` | `^NDX` | `NDX Index` | `^NDX`, `NASDAQ-100`, `NASDAQ100` |

## Pricing convention

- **Yahoo Finance**: `auto_adjust=True`, closes adjusted for splits and dividends (NVIDIA's
  10-for-1 split of June 2024 does not appear as a -90% return).
- **Bloomberg**: `PX_LAST` with `adjustmentSplit`, `adjustmentNormal` and `adjustmentAbnormal`
  requested. Bloomberg and Yahoo adjustment methods are not guaranteed to be identical; the source
  is therefore always reported.
- **Bloomberg status: written against the documented `blpapi` API but not tested against a real
  Bloomberg connection**, as the team has no authorized Terminal access. Without `blpapi` or a
  Terminal, `auto` moves on to Yahoo.

## Cache (`cache.py`)

Real provider data only, stored in `data/cache/` (git-ignored): one CSV (prices) and one JSON
(tickers, period, source, `as_of`) per request.

- An entry younger than `MM_CACHE_TTL` seconds is reused without downloading
  (`source = "yahoo (cache)"`), which avoids hitting Yahoo at every dashboard refresh.
- If every live provider fails, the most recent valid entry for the same tickers, restricted to
  the requested period, is returned with `source = "cache (yahoo)"`, its original `as_of` and a
  warning.
- Corrupted entries are ignored.

## Configuration

| Variable | Default | Role |
|---|---|---|
| `MM_CACHE_DIR` | `data/cache` | cache folder |
| `MM_CACHE_TTL` | `900` | cache lifetime in seconds |
| `BLOOMBERG_HOST` / `BLOOMBERG_PORT` | `localhost` / `8194` | Bloomberg connection |

Bloomberg SDK (only with an authorized Terminal):
`pip install blpapi --index-url=https://blpapi.bloomberg.com/repository/releases/python/simple/`

## Files

```
providers/
  base.py       DataProvider interface, COLUMNS, ProviderError
  tickers.py    internal ticker <-> Yahoo / Bloomberg symbols
  cleaning.py   clean_prices, validate_prices, sort_prices, coverage_warning
  yahoo.py      YahooProvider (yfinance)
  bloomberg.py  BloombergProvider (blpapi) — untested without Terminal access
  cache.py      PriceCache
  service.py    get_prices
```

Adding a source: subclass `DataProvider`, implement `get_history` ending with
`return clean_prices(raw, ticker)`, and add it to `PROVIDERS` in `service.py`.

## Tests

```bash
python -m pytest tests/test_providers.py -q
```

The tests never use the network: Yahoo and Bloomberg are replaced by fakes (`monkeypatch`) and
the cache writes to a temporary folder (`tmp_path`). Results are identical on every machine and
in the CI.
