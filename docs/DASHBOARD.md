# Dashboard: `market_monitor/app.py`

Interactive Dash application comparing NVIDIA (NVDA) with the NASDAQ-100 (NDX), following
[INTERFACES.md](INTERFACES.md). It only displays: prices come from `get_prices()`
([DATA.md](DATA.md)) and every return or risk figure from `analyze()`
([FINANCIAL_ANALYTICS.md](FINANCIAL_ANALYTICS.md)).

## Run

```bash
python -m market_monitor.app             # http://127.0.0.1:8050
gunicorn market_monitor.app:server       # production, Linux
```

| Variable | Default | Role |
|---|---|---|
| `MM_HOST` / `MM_PORT` | `127.0.0.1` / `8050` | address, with `python -m market_monitor.app` only |
| `MM_PROVIDER` | `auto` | data source selected at page load: `auto`, `yahoo`, `bloomberg` or `demo` |
| `MM_DEBUG` | off | `1` enables the Dash debug mode (development only) |

The data layer variables (`MM_CACHE_DIR`, `MM_CACHE_TTL`...) also apply.

## Files

```
market_monitor/
  app.py             layout, callbacks, create_app(), app, server
  charts.py          Plotly figures (drawing only)
  assets/style.css   dark theme and responsive layout, loaded automatically by Dash
tests/test_app.py    dashboard tests, without network
```

## Callbacks

```
period, dates, source, risk-free rate, Refresh button, timer
    -> load_data()  : get_prices() + analyze()  -> dcc.Store (JSON in the browser)
dcc.Store, charted instruments
    -> render()     : messages, status, KPI cards, charts, tables
period              -> toggle_custom_dates()    : shows the date picker
refresh frequency   -> set_timer()              : sets or stops dcc.Interval
```

Separating loading from display means that showing or hiding an instrument does not download
anything.

## Choices

- **Two price charts** rather than two y-axes: USD and index points have no common scale, and a
  double axis would suggest a relation that does not exist. The base 100 chart is the comparison.
- **Charted instruments** only changes the charts. The KPI cards always compare NVDA with NDX,
  since beta and correlation need both.
- **Refresh**: preset periods are recomputed from today's date each time. Within the cache lifetime
  (15 minutes by default) a refresh reuses the cached prices; "Data retrieved" shows their real age.
- **Provenance** is always visible: downloaded, recent cache, old cache (fallback) or demo. Demo
  charts also carry a "SYNTHETIC DATA" watermark, kept on exported images.
- **Errors** (no provider, period too short, invalid rate) are displayed in a message. The cards
  then show N/A and the charts are cleared, so old values are never shown for a new period.

## Limitations

- Daily closes only: during a US session, the last point may be a provisional price.
- One download at a time per server process, because yfinance is not safe with parallel calls.

## Tests

```bash
python -m pytest tests/test_app.py -q
```
