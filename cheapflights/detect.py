"""Decide which price changes are worth a notification."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .models import Offer, Watch
from .store import Store


@dataclass
class Rules:
    min_drop_pct: float = 5.0        # cheapest-for-date must fall at least this much...
    min_drop_abs: float = 20.0       # ...and at least this many currency units
    flight_drop_pct: float = 15.0    # a specific flight must fall this much to alert on its own

    @classmethod
    def from_settings(cls, s: dict) -> "Rules":
        r = s.get("rules", {}) or {}
        return cls(**{k: float(v) for k, v in r.items() if k in cls.__dataclass_fields__})


@dataclass
class Alert:
    kind: str                         # drop | new_low | flight_drop | target
    watch: Watch
    offer: Offer
    previous: float | None = None
    reasons: list[str] = field(default_factory=list)
    also: list[str] = field(default_factory=list)   # other rule kinds this alert satisfied

    @property
    def kinds(self) -> list[str]:
        return [self.kind, *self.also]

    @property
    def drop_pct(self) -> float | None:
        if not self.previous:
            return None
        return (self.previous - self.offer.price) / self.previous * 100


def _significant(old: float, new: float, pct: float, abs_: float) -> bool:
    return old - new >= abs_ and (old - new) / old * 100 >= pct


def detect(store: Store, watch: Watch, run_at: str, offers: list[Offer], rules: Rules) -> list[Alert]:
    live = [o for o in offers if not o.cached] or offers
    if not live:
        return []
    prev_run = store.previous_run(watch.key, run_at)
    alerts: dict[tuple, Alert] = {}

    by_date: dict[date, list[Offer]] = {}
    for o in live:
        by_date.setdefault(o.depart_date, []).append(o)

    for day, day_offers in by_date.items():
        best = min(day_offers, key=lambda o: o.price)
        live_only = not best.cached
        hits: list[tuple[str, float | None, str]] = []   # (kind, previous price, reason)

        # 1. Target price. Alert once, then again only if it drops further.
        if watch.max_price is not None and best.price <= watch.max_price:
            last = store.last_alert_price(watch.key, day, "target")
            if last is None or best.price < last:
                hits.append(("target", None, f"at or under your {watch.currency} {watch.max_price:,.0f} target"))

        # 2. Lowest ever seen for this date.
        low = store.all_time_low(watch.key, day, run_at, live_only)
        if low and _significant(low, best.price, rules.min_drop_pct, rules.min_drop_abs):
            last = store.last_alert_price(watch.key, day, "new_low")
            if last is None or best.price < last:
                hits.append(("new_low", low, f"lowest seen so far (previous low {watch.currency} {low:,.0f})"))

        # 3. Drop versus the last check.
        if prev_run:
            before = store.cheapest_in_run(watch.key, day, prev_run, live_only)
            if before and _significant(before, best.price, rules.min_drop_pct, rules.min_drop_abs):
                hits.append(("drop", before, f"down from {watch.currency} {before:,.0f} at the last check"))

        # One alert per date: kind = highest priority hit, all reasons listed.
        if hits:
            kinds = [h[0] for h in hits]
            prev = next((h[1] for h in hits if h[0] == "drop"), None) or next((h[1] for h in hits if h[1]), None)
            a = Alert(kinds[0], watch, best, prev, [h[2] for h in hits])
            a.also = kinds[1:]
            alerts[(day, "date")] = a

    # 4. A specific flight got cheaper, even if it isn't the cheapest option.
    if prev_run:
        before = store.flight_prices_in_run(watch.key, prev_run)
        seen = set()
        for o in sorted(live, key=lambda o: o.price):
            if o.flight_id in seen or o.flight_id not in before:
                continue
            seen.add(o.flight_id)
            old = before[o.flight_id]
            if _significant(old, o.price, rules.flight_drop_pct, rules.min_drop_abs):
                if any(a.offer.flight_id == o.flight_id for a in alerts.values()):
                    continue
                alerts[(o.depart_date, "flight_drop", o.flight_id)] = Alert(
                    "flight_drop", watch, o, old,
                    [f"{' '.join(o.flight_numbers) or 'this flight'} down from {o.currency} {old:,.0f}"])

    return list(alerts.values())


def record_alerts(store: Store, watch: Watch, alerts: list[Alert]) -> None:
    """Remember sent alerts so the same price isn't announced twice."""
    for a in alerts:
        for kind in a.kinds:
            store.record_alert(watch.key, a.offer.depart_date, kind, a.offer.price,
                               a.offer.flight_id if kind == "flight_drop" else None)
