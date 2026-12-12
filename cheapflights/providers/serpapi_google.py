"""Google Flights via SerpApi.

Google Flights covers almost every airline that matters for Australia-Bali:
Jetstar, Virgin Australia, Qantas, AirAsia (Indonesia AirAsia), Batik Air,
Garuda, Lion Air, Scoot and Singapore (via SIN), Malaysia (via KUL), etc.
It also returns Google's own "price insights" (low / typical / high), which
we surface in alerts.
"""
from __future__ import annotations

import os
from datetime import date

from ..models import Offer, Watch
from .base import Provider

CABINS = {"economy": 1, "premium_economy": 2, "business": 3, "first": 4}


class SerpApiGoogleFlights(Provider):
    name = "google_flights"
    env_vars = ("SERPAPI_KEY",)
    url = "https://serpapi.com/search.json"

    def search(self, watch: Watch, day: date) -> list[Offer]:
        params = {
            "engine": "google_flights",
            "api_key": os.environ["SERPAPI_KEY"],
            "departure_id": watch.origin,
            "arrival_id": watch.destination,
            "outbound_date": day.isoformat(),
            "type": 2,  # one-way
            "adults": watch.adults,
            "children": watch.children,
            "infants_on_lap": watch.infants,
            "travel_class": CABINS.get(watch.cabin, 1),
            "currency": watch.currency,
            "hl": "en",
            "gl": "au",
        }
        if watch.max_stops is not None:
            # SerpApi: 1 = nonstop only, 2 = 1 stop or fewer, 3 = 2 stops or fewer
            params["stops"] = min(watch.max_stops, 2) + 1
        data = self._request("GET", self.url, params=params)
        return parse(data, watch, day)


def parse(data: dict, watch: Watch, day: date) -> list[Offer]:
    insights = data.get("price_insights") or {}
    note = None
    if insights.get("price_level"):
        rng = insights.get("typical_price_range") or []
        note = f"Google says prices are {insights['price_level']}"
        if len(rng) == 2:
            note += f" (typical {watch.currency} {rng[0]}-{rng[1]})"
    link = (data.get("search_metadata") or {}).get("google_flights_url")

    offers = []
    for group in (data.get("best_flights") or []) + (data.get("other_flights") or []):
        legs = group.get("flights") or []
        if not legs or group.get("price") is None:
            continue
        offers.append(Offer(
            provider="google_flights",
            origin=watch.origin,
            destination=watch.destination,
            depart_date=day,
            price=float(group["price"]),
            currency=watch.currency,
            airlines=sorted({l.get("airline", "") for l in legs if l.get("airline")}),
            flight_numbers=[l.get("flight_number", "").replace(" ", "") for l in legs if l.get("flight_number")],
            depart_time=_iso(legs[0].get("departure_airport", {}).get("time")),
            arrive_time=_iso(legs[-1].get("arrival_airport", {}).get("time")),
            stops=len(legs) - 1,
            duration_min=group.get("total_duration"),
            booking_url=link,
            note=note,
        ))
    return offers


def _iso(t: str | None) -> str | None:
    # SerpApi gives "2026-12-14 06:05"
    return t.replace(" ", "T") if t else None
