"""Bloomberg provider, through the official ``blpapi`` Python SDK.

STATUS: written against the documented blpapi API, NOT tested against a real
Bloomberg connection (the team has no authorized Terminal access). Without
``blpapi`` or a reachable Terminal, ``get_history`` raises ``ProviderError``.
The unit tests cover the ticker mapping, the conversion of Bloomberg rows to
the canonical format and the failure path, with no Bloomberg connection.

Requirements:
- an authorized Bloomberg Terminal on the same machine (Desktop API,
  localhost:8194) or a B-PIPE / Server API host;
- ``pip install blpapi --index-url=https://blpapi.bloomberg.com/repository/releases/python/simple/``
- optional ``BLOOMBERG_HOST`` / ``BLOOMBERG_PORT`` environment variables.

Request: ``HistoricalDataRequest`` on ``//blp/refdata``, field ``PX_LAST``,
daily. Pricing convention: split and dividend adjustments are requested
(``adjustmentSplit``, ``adjustmentNormal``, ``adjustmentAbnormal``) to get
close to Yahoo's adjusted closes; the two adjustment methods are not
guaranteed to be identical, so the source is always reported.
"""

from __future__ import annotations

import os
from datetime import date

import pandas as pd

from .base import DataProvider, ProviderError
from .cleaning import clean_prices
from .tickers import normalize_ticker, to_bloomberg


class BloombergProvider(DataProvider):
    name = "bloomberg"

    def __init__(self, host: str | None = None, port: int | None = None, timeout_ms: int = 10_000):
        self.host = host or os.getenv("BLOOMBERG_HOST", "localhost")
        self.port = int(port or os.getenv("BLOOMBERG_PORT", "8194"))
        self.timeout_ms = timeout_ms

    def get_history(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        ticker = normalize_ticker(ticker)
        rows = self._request(to_bloomberg(ticker), start, end)
        if not rows:
            raise ProviderError(f"Bloomberg returned no data for {ticker}")
        return clean_prices(pd.DataFrame(rows), ticker)

    def _request(self, security: str, start: date, end: date) -> list[dict]:
        """Send one HistoricalDataRequest; return a list of {"date", "close"}."""
        try:
            import blpapi
        except ImportError as exc:
            raise ProviderError("blpapi is not installed (no Bloomberg access)") from exc

        options = blpapi.SessionOptions()
        options.setServerHost(self.host)
        options.setServerPort(self.port)
        session = blpapi.Session(options)
        if not session.start():
            raise ProviderError(f"cannot connect to Bloomberg at {self.host}:{self.port}")
        try:
            if not session.openService("//blp/refdata"):
                raise ProviderError("cannot open the //blp/refdata service")
            request = session.getService("//blp/refdata").createRequest("HistoricalDataRequest")
            request.getElement("securities").appendValue(security)
            request.getElement("fields").appendValue("PX_LAST")
            request.set("startDate", start.strftime("%Y%m%d"))
            request.set("endDate", end.strftime("%Y%m%d"))
            request.set("periodicitySelection", "DAILY")
            request.set("adjustmentSplit", True)
            request.set("adjustmentNormal", True)
            request.set("adjustmentAbnormal", True)
            session.sendRequest(request)
            return self._read_response(session, blpapi)
        finally:
            session.stop()

    def _read_response(self, session, blpapi) -> list[dict]:
        """Read events until the final RESPONSE and collect the data points."""
        rows: list[dict] = []
        while True:
            event = session.nextEvent(self.timeout_ms)
            if event.eventType() == blpapi.Event.TIMEOUT:
                raise ProviderError("Bloomberg request timed out")
            for msg in event:
                if not msg.hasElement("securityData"):
                    continue
                security_data = msg.getElement("securityData")
                if security_data.hasElement("securityError"):
                    raise ProviderError(str(security_data.getElement("securityError")))
                field_data = security_data.getElement("fieldData")
                for i in range(field_data.numValues()):
                    point = field_data.getValueAsElement(i)
                    close = point.getElementAsFloat("PX_LAST") if point.hasElement("PX_LAST") else None
                    rows.append({"date": point.getElementAsDatetime("date"), "close": close})
            if event.eventType() == blpapi.Event.RESPONSE:
                return rows
