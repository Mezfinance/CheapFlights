"""Google Flights, fetched directly. No API key, no per-search cost.

`fast-flights` builds the protobuf `tfs` query; we fetch the page with its
`primp` client (browser-like TLS fingerprint) but with a timeout, because the
library's own fetch has none and can hang. We parse the embedded JSON ourselves because
the library's parser crashes on itineraries without a price and drops flight
numbers, which we need for per-flight drop tracking.

The payload is Google's internal format and can change without notice. If it
does, `parse_payload` raises ProviderError and the other providers carry on.
Requests are spaced out (see DELAY) to stay polite and avoid being blocked.

Google sometimes answers with a "Verifying..." JavaScript bot check
(`/sgsync` redirect). We deliberately do not try to solve it (personal-use
scope, no circumvention): we ask once more later with a fresh session, and
otherwise skip that date until the next scheduled check.
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
from datetime import date

from ..models import Offer, Watch
from .base import Provider, ProviderError

DELAY = float(os.environ.get("GOOGLE_DELAY_SECONDS", "4"))
RETRIES = int(os.environ.get("GOOGLE_RETRIES", "1"))
TIMEOUT = float(os.environ.get("GOOGLE_TIMEOUT_SECONDS", "30"))
URL = "https://www.google.com/travel/flights"
SEATS = {"economy": "economy", "premium_economy": "premium-economy", "business": "business", "first": "first"}
_SCRIPT = re.compile(r"<script[^>]*class=\"ds:1\"[^>]*>(.*?)</script>", re.S)


class GoogleFlightsDirect(Provider):
    name = "google"
    env_vars = ()   # always on

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._last = 0.0

    def search(self, watch: Watch, day: date) -> list[Offer]:
        try:
            from fast_flights import FlightQuery, Passengers, create_query
            from primp import Client
        except ImportError as e:  # pragma: no cover
            raise ProviderError(
                f"google: can't load fast-flights ({e}). Run: {sys.executable} -m pip install -r requirements.txt"
            ) from e

        q = create_query(
            flights=[FlightQuery(date=day.isoformat(), from_airport=watch.origin, to_airport=watch.destination,
                                 max_stops=watch.max_stops, airlines=watch.airlines or None)],
            trip="one-way",
            seat=SEATS.get(watch.cabin, "economy"),
            passengers=Passengers(adults=watch.adults, children=watch.children, infants_on_lap=watch.infants),
            language="en",
            currency=watch.currency,
        )
        last_err: ProviderError | None = None
        for attempt in range(RETRIES + 1):
            # Space requests out; back off harder after Google serves an interstitial.
            gap = DELAY * (1 + 2 * attempt) + random.uniform(0, DELAY / 2)
            wait = self._last + gap - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                # A fresh client (new cookies) each attempt; bot checks usually don't repeat.
                client = Client(impersonate="chrome_145", impersonate_os="macos", referer=True,
                                cookie_store=True, timeout=TIMEOUT,
                                proxy=os.environ.get("GOOGLE_PROXY") or None)
                html = client.get(URL, params=q.params()).text
                return parse_html(html, watch, day, url=q.url())
            except ProviderError as e:
                last_err = e
            except Exception as e:
                last_err = ProviderError(f"google: fetch failed: {e}")
            finally:
                self._last = time.monotonic()
        raise last_err


def parse_html(html: str, watch: Watch, day: date, url: str | None = None) -> list[Offer]:
    m = _SCRIPT.search(html)
    if not m:
        low = html.lower()
        if "sgsync" in low or "verifying your" in low:
            raise ProviderError("google: served a bot check instead of results; skipped, will try again next check")
        hint = "consent/captcha page" if ("consent" in low or "captcha" in low) else "unexpected page"
        raise ProviderError(f"google: no results data ({hint}, {len(html)} bytes)")
    js = m.group(1)
    if "data:" not in js:
        raise ProviderError("google: results script has no data")
    raw = js.split("data:", 1)[1].rsplit(",", 1)[0]
    if raw.rstrip().endswith("errorHasStatus: true"):
        return []  # Google's "no flights found"
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ProviderError(f"google: payload not JSON: {e}") from e
    return parse_payload(payload, watch, day, url)


def parse_payload(payload: list, watch: Watch, day: date, url: str | None = None) -> list[Offer]:
    """Blocks 2 ("best") and 3 ("other") hold itineraries:
    itinerary[0] = [carrier, [airline names], [segments], origin, [y,m,d], [h,m], dest, [y,m,d], [h,m], minutes, ...]
    itinerary[1] = [[null, total_price], token]
    segment[22]  = [carrier_code, flight_number, null, airline_name]
    """
    offers, seen = [], set()
    try:
        groups = [(payload[i] or [None])[0] or [] for i in (2, 3)]
    except (IndexError, TypeError) as e:
        raise ProviderError(f"google: payload shape changed: {e}") from e
    for group in groups:
        for item in group:
            try:
                o = _offer(item, watch, day, url)
            except (IndexError, TypeError, ValueError):
                continue  # skip one odd itinerary rather than lose the whole page
            if o and (o.flight_id, o.price) not in seen:
                seen.add((o.flight_id, o.price))
                offers.append(o)
    return offers


def _offer(item: list, watch: Watch, day: date, url: str | None) -> Offer | None:
    it, pricing = item[0], item[1]
    price = pricing[0][1] if pricing and pricing[0] else None
    if price is None:
        return None  # sold out / price unavailable
    segs = it[2] or []
    numbers = [f"{s[22][0]}{s[22][1]}" for s in segs if len(s) > 22 and s[22]]
    return Offer(
        provider="google",
        origin=watch.origin,
        destination=watch.destination,
        depart_date=day,
        price=float(price),
        currency=watch.currency,
        airlines=list(it[1] or []),
        flight_numbers=numbers,
        depart_time=_dt(it[4], it[5]),
        arrive_time=_dt(it[7], it[8]),
        stops=max(len(segs) - 1, 0),
        duration_min=it[9],
        booking_url=url,
    )


def _dt(d: list | None, t: list | None) -> str | None:
    """Google omits zero parts: [7] = 07:00, [None, 20] = 00:20."""
    if not d:
        return None
    t = [*(t or []), None, None]
    return f"{d[0]:04d}-{d[1]:02d}-{d[2]:02d}T{t[0] or 0:02d}:{t[1] or 0:02d}"
