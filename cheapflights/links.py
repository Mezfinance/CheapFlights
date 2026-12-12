"""Pre-filled search links for sites we don't (and shouldn't) scrape.

Airline sites like Jetstar and AirAsia are behind bot protection and their
terms forbid automated scraping. Their fares still reach us through Google
Flights, so alerts carry these links for confirming and booking direct,
which is usually cheapest and easiest to change.
"""
from __future__ import annotations

from datetime import date
from urllib.parse import quote


def search_links(origin: str, destination: str, day: date, adults: int = 1, children: int = 0) -> dict[str, str]:
    o, d = origin.upper(), destination.upper()
    # Child ages are unknown; 8 is a stand-in that prices as a child (2-11).
    sky_kids = f"&childrenv2={'%7C'.join(['8'] * children)}" if children else ""
    kayak_kids = f"/children-{'-'.join(['8'] * children)}" if children else ""
    return {
        "Google Flights": "https://www.google.com/travel/flights?q="
                          + quote(f"one way flights from {o} to {d} on {day.isoformat()}"),
        "Skyscanner": f"https://www.skyscanner.com.au/transport/flights/{o.lower()}/{d.lower()}/"
                      f"{day:%y%m%d}/?adultsv2={adults}{sky_kids}&rtn=0",
        "Kayak": f"https://www.kayak.com.au/flights/{o}-{d}/{day.isoformat()}/{adults}adults{kayak_kids}?sort=price_a",
        "Jetstar": f"https://www.jetstar.com/au/en/booking/search-flights?origin1={o}&destination1={d}"
                   f"&departuredate1={day.isoformat()}&adult={adults}&child={children}&currency=AUD",
        "AirAsia": f"https://www.airasia.com/flights/search/?origin={o}&destination={d}"
                   f"&departDate={day:%d/%m/%Y}&tripType=O&adult={adults}&child={children}&locale=en-gb&currency=AUD",
        "Virgin Australia": "https://www.virginaustralia.com/au/en/",
        "Qantas": "https://www.qantas.com/au/en.html",
    }
