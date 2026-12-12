"""Travelpayouts / Aviasales data API.

Free, but prices are cached from searches other users made in the last few
days, so treat them as a signal to go and check, not a guaranteed fare.
One call covers a whole month, so we fetch once per watch and slice by date.
"""
from __future__ import annotations

import os
from datetime import date

from ..models import Offer, Watch
from .base import Provider


class Travelpayouts(Provider):
    name = "travelpayouts"
    env_vars = ("TRAVELPAYOUTS_TOKEN",)
    url = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._cache: dict[tuple, list[dict]] = {}

    def search(self, watch: Watch, day: date) -> list[Offer]:
        month = day.strftime("%Y-%m")
        key = (watch.origin, watch.destination, month, watch.currency)
        if key not in self._cache:
            params = {
                "origin": watch.origin,
                "destination": watch.destination,
                "departure_at": month,
                "one_way": "true",
                "direct": "true" if watch.max_stops == 0 else "false",
                "currency": watch.currency.lower(),
                "sorting": "price",
                "limit": 1000,
                "token": os.environ["TRAVELPAYOUTS_TOKEN"],
            }
            self._cache[key] = self._request("GET", self.url, params=params).get("data") or []
        return parse(self._cache[key], watch, day)


def parse(rows: list[dict], watch: Watch, day: date) -> list[Offer]:
    offers = []
    for r in rows:
        dep = r.get("departure_at") or ""
        if not dep.startswith(day.isoformat()) or r.get("price") is None:
            continue
        airline = r.get("airline", "")
        offers.append(Offer(
            provider="travelpayouts",
            origin=watch.origin,
            destination=watch.destination,
            depart_date=day,
            price=float(r["price"]) * (watch.adults + watch.children),  # per-seat price; rough for children
            currency=watch.currency,
            airlines=[airline] if airline else [],
            flight_numbers=[f"{airline}{r['flight_number']}"] if r.get("flight_number") else [],
            depart_time=dep[:19] or None,
            stops=int(r.get("transfers", 0)),
            duration_min=r.get("duration_to") or r.get("duration"),
            booking_url=f"https://www.aviasales.com{r['link']}" if r.get("link") else None,
            cached=True,
        ))
    return offers
