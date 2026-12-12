"""Duffel: live, bookable fares pulled straight from airline systems (NDC/GDS).

Use a `duffel_live_...` token for real prices; `duffel_test_...` tokens only
return the fictional "Duffel Airways". Airline coverage depends on your
Duffel account, so check which carriers it returns for your routes.
"""
from __future__ import annotations

import os
import re
from datetime import date

from ..models import Offer, Watch
from .base import Provider


class Duffel(Provider):
    name = "duffel"
    env_vars = ("DUFFEL_TOKEN",)
    url = "https://api.duffel.com/air/offer_requests"

    def search(self, watch: Watch, day: date) -> list[Offer]:
        headers = {
            "Authorization": f"Bearer {os.environ['DUFFEL_TOKEN']}",
            "Duffel-Version": "v2",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        body = {"data": {
            "slices": [{"origin": watch.origin, "destination": watch.destination,
                        "departure_date": day.isoformat()}],
            # Duffel prices children by age; we assume 8 for children and 1 for lap infants.
            "passengers": [{"type": "adult"} for _ in range(watch.adults)]
                          + [{"age": 8} for _ in range(watch.children)]
                          + [{"age": 1} for _ in range(watch.infants)],
            "cabin_class": watch.cabin,
        }}
        if watch.max_stops is not None:
            body["data"]["max_connections"] = min(watch.max_stops, 2)
        data = self._request("POST", self.url, params={"return_offers": "true"},
                             headers=headers, json=body)
        return parse(data, watch, day)


def parse(data: dict, watch: Watch, day: date) -> list[Offer]:
    offers = []
    for o in (data.get("data") or {}).get("offers") or []:
        segs = (o.get("slices") or [{}])[0].get("segments") or []
        if not segs:
            continue
        offers.append(Offer(
            provider="duffel",
            origin=watch.origin,
            destination=watch.destination,
            depart_date=day,
            price=float(o["total_amount"]),
            currency=o.get("total_currency", watch.currency),
            airlines=sorted({(s.get("marketing_carrier") or {}).get("name", "") for s in segs} - {""}),
            flight_numbers=[f"{(s.get('marketing_carrier') or {}).get('iata_code', '')}"
                            f"{s.get('marketing_carrier_flight_number', '')}" for s in segs],
            depart_time=segs[0].get("departing_at"),
            arrive_time=segs[-1].get("arriving_at"),
            stops=len(segs) - 1,
            duration_min=_iso_duration_min((o.get("slices") or [{}])[0].get("duration")),
            booking_url=None,  # Duffel offers are booked via the API, not a public URL
        ))
    return offers


def _iso_duration_min(s: str | None) -> int | None:
    if not s:
        return None
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?", s)
    if not m:
        return None
    d, h, mi = (int(x or 0) for x in m.groups())
    return d * 1440 + h * 60 + mi
