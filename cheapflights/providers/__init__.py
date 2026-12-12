"""Provider registry. A provider is active when all its env vars are set."""
from __future__ import annotations

import os

from .base import Provider, ProviderError, filter_offers
from .duffel import Duffel
from .google_direct import GoogleFlightsDirect
from .serpapi_google import SerpApiGoogleFlights
from .travelpayouts import Travelpayouts

# GoogleFlightsDirect needs no key and is always on; the rest switch on with their keys.
ALL: list[type[Provider]] = [GoogleFlightsDirect, SerpApiGoogleFlights, Duffel, Travelpayouts]


def active_providers(only: list[str] | None = None) -> list[Provider]:
    out = []
    for cls in ALL:
        if only and cls.name not in only:
            continue
        if all(os.environ.get(v) for v in cls.env_vars):
            out.append(cls())
    return out


__all__ = ["ALL", "Provider", "ProviderError", "active_providers", "filter_offers"]
