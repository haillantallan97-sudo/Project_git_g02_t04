"""Check a running dashboard from the outside, with the demo data.

    python scripts/smoke_test.py                         # http://127.0.0.1:8050
    python scripts/smoke_test.py http://127.0.0.1:9000

Sends the same requests as a browser: page, layout, data callback, then display
callback. Demo data are synthetic, so no external provider is needed. Standard
library only. Exit code 0 if everything works, 1 otherwise.
"""

import json
import sys
import time
import urllib.error
import urllib.request

# Values of the controls sent to load_data() in market_monitor/app.py.
DEMO_VALUES = {
    "period.value": "Custom",
    "dates.start_date": "2025-01-06",
    "dates.end_date": "2025-01-17",
    "provider.value": "demo",
    "risk-free.value": 0,
}


def request(url, body=None):
    """GET, or POST when there is a body. Returns the text of the response."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=30) as response:
        return response.read().decode()


def wait_until_ready(url, seconds=60):
    """The server needs a few seconds to start: retry until it answers."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            return request(url)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            if time.monotonic() > deadline:
                raise AssertionError(f"no answer from {url} after {seconds} s: {error}") from error
            time.sleep(0.5)


def run_callback(base_url, callback, values):
    """Run one Dash callback, as the browser does."""
    inputs = [{**item, "value": values.get(f"{item['id']}.{item['property']}")} for item in callback["inputs"]]
    names = [name.rsplit(".", 1) for name in callback["output"].strip(".").split("...")]
    outputs = [{"id": component, "property": prop} for component, prop in names]
    answer = request(f"{base_url}/_dash-update-component", {
        "output": callback["output"],
        "outputs": outputs if len(outputs) > 1 else outputs[0],
        "inputs": inputs, "changedPropIds": [], "state": [],
    })
    return json.loads(answer)["response"]


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f"ok  {message}")


def main(base_url):
    check("Market Monitor" in wait_until_ready(base_url), "the page is served")

    callbacks = json.loads(request(f"{base_url}/_dash-dependencies"))
    load = next(c for c in callbacks if c["output"] == "store.data")
    display = next(c for c in callbacks if "base100-chart.figure" in c["output"])

    store = run_callback(base_url, load, DEMO_VALUES)["store"]["data"]
    check(store["error"] is None, "the demo data are loaded and analysed")
    check(store["is_demo"] is True, "the demo data are labelled as synthetic")
    check(store["metrics"]["beta"] is not None, "the risk metrics are calculated")

    page = run_callback(base_url, display, {"store.data": store, "tickers.value": ["NVDA", "NDX"]})
    check(len(page["base100-chart"]["figure"]["data"]) == 2, "the chart shows NVDA and NDX")
    check(len(page["kpis"]["children"]) == 6, "the six KPI cards are displayed")


if __name__ == "__main__":
    address = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8050"
    try:
        main(address.rstrip("/"))
    except (AssertionError, urllib.error.URLError) as problem:
        sys.exit(f"FAILED  {problem}")
    print("Smoke test passed")
