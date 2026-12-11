from __future__ import annotations

import logging
import time
from datetime import date

import requests

from ..models import Offer, Watch

log = logging.getLogger(__name__)


class ProviderError(RuntimeError):
    pass


class Provider:
    """Base class. Subclasses implement `search` for one leg on one date."""

    name = "base"
    env_vars: tuple[str, ...] = ()
    timeout = 45

    def __init__(self, session: requests.Session | None = None):
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", "cheapflights-price-watcher/0.1")

    def search(self, watch: Watch, day: date) -> list[Offer]:  # pragma: no cover
        raise NotImplementedError

    def _request(self, method: str, url: str, retries: int = 2, **kw) -> dict:
        """HTTP with a short backoff on 429/5xx. Never hangs: always has a timeout."""
        kw.setdefault("timeout", self.timeout)
        last = None
        for attempt in range(retries + 1):
            try:
                r = self.session.request(method, url, **kw)
            except requests.RequestException as e:
                last = e
            else:
                if r.status_code < 400:
                    return r.json()
                last = ProviderError(f"{self.name}: HTTP {r.status_code}: {r.text[:300]}")
                if r.status_code not in (429, 500, 502, 503, 504):
                    break
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
        raise ProviderError(str(last))


def filter_offers(watch: Watch, offers: list[Offer]) -> list[Offer]:
    out = []
    for o in offers:
        if watch.max_stops is not None and o.stops > watch.max_stops:
            continue
        if watch.airlines:
            codes = {f[:2].upper() for f in o.flight_numbers} | {a.upper() for a in o.airlines}
            if not codes & set(watch.airlines):
                continue
        out.append(o)
    return out
