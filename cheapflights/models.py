"""Core data types: what we watch, and what providers return."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
import hashlib


@dataclass
class Watch:
    """A flight leg we want to track.

    Each leg is tracked as a one-way so that an expensive outbound
    (e.g. MEL->DPS) doesn't hide a cheap return, and vice versa.
    """

    name: str
    origin: str                      # IATA airport or city code, e.g. MEL
    destination: str                 # e.g. DPS
    depart_from: date                # first acceptable departure date
    depart_to: date | None = None    # last acceptable departure date (inclusive); None = single date
    adults: int = 1
    children: int = 0                # aged 2-11, own seat
    infants: int = 0                 # under 2, on an adult's lap
    cabin: str = "economy"
    currency: str = "AUD"
    max_price: float | None = None   # alert whenever the total price is at or below this
    max_stops: int | None = None
    airlines: list[str] = field(default_factory=list)  # optional IATA filter, e.g. ["JQ", "QZ"]

    def __post_init__(self) -> None:
        self.origin = self.origin.upper()
        self.destination = self.destination.upper()
        self.airlines = [a.upper() for a in self.airlines]
        if self.depart_to is None:
            self.depart_to = self.depart_from
        if self.depart_to < self.depart_from:
            raise ValueError(f"{self.name}: depart_to is before depart_from")
        if self.adults < 1 or self.adults + self.children + self.infants > 9:
            raise ValueError(f"{self.name}: need 1-9 passengers including at least one adult")
        if self.infants > self.adults:
            raise ValueError(f"{self.name}: each lap infant needs an adult")

    @property
    def key(self) -> str:
        pax = f"{self.adults}" + (f"+{self.children}c" if self.children else "") + (f"+{self.infants}i" if self.infants else "")
        return f"{self.origin}-{self.destination}-{self.depart_from}-{self.depart_to}-{pax}-{self.cabin}"

    @property
    def passengers(self) -> int:
        """Everyone on the booking; prices are totals for all of them."""
        return self.adults + self.children + self.infants

    @property
    def party(self) -> str:
        parts = [f"{self.adults} adult" + ("s" if self.adults > 1 else "")]
        if self.children:
            parts.append(f"{self.children} child" + ("ren" if self.children > 1 else ""))
        if self.infants:
            parts.append(f"{self.infants} infant" + ("s" if self.infants > 1 else ""))
        return ", ".join(parts)

    def dates(self, today: date | None = None) -> list[date]:
        """Departure dates still in the future (or today)."""
        today = today or date.today()
        out, d = [], max(self.depart_from, today)
        while d <= self.depart_to:
            out.append(d)
            d += timedelta(days=1)
        return out


@dataclass
class Offer:
    """One priced itinerary for one leg on one date, from one provider."""

    provider: str
    origin: str
    destination: str
    depart_date: date
    price: float                     # total for all passengers
    currency: str
    airlines: list[str]              # marketing carrier names or codes
    flight_numbers: list[str]
    depart_time: str | None = None   # ISO datetime string, local
    arrive_time: str | None = None
    stops: int = 0
    duration_min: int | None = None
    booking_url: str | None = None
    cached: bool = False             # True when the provider returns cached, not live, prices
    note: str | None = None          # e.g. Google "price level: low"

    @property
    def flight_id(self) -> str:
        """Stable identity for a specific itinerary, across providers."""
        nums = ",".join(self.flight_numbers) or ",".join(self.airlines)
        raw = f"{self.origin}{self.destination}{self.depart_date}{nums}"
        return hashlib.sha1(raw.encode()).hexdigest()[:12]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["depart_date"] = self.depart_date.isoformat()
        return d

    def summary(self) -> str:
        stops = "direct" if self.stops == 0 else f"{self.stops} stop" + ("s" if self.stops > 1 else "")
        time = f" {self.depart_time[11:16]}" if self.depart_time and len(self.depart_time) >= 16 else ""
        flights = " ".join(self.flight_numbers) or "/".join(self.airlines)
        tag = " (cached)" if self.cached else ""
        return (f"{self.currency} {self.price:,.0f}  {self.origin}->{self.destination} "
                f"{self.depart_date:%a %d %b}{time}  {flights}  {stops}  via {self.provider}{tag}")
