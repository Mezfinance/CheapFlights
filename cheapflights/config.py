"""Load watches and settings from watches.yaml and environment variables."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import yaml

from .models import Watch

DEFAULT_WATCHES = Path(os.environ.get("CHEAPFLIGHTS_WATCHES", "watches.yaml"))
DEFAULT_DB = Path(os.environ.get("CHEAPFLIGHTS_DB", "data/prices.db"))


def load_dotenv(path: str | Path = ".env") -> None:
    """Minimal .env loader so we don't need python-dotenv. Existing env vars win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def _to_date(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def load_config(path: str | Path = DEFAULT_WATCHES) -> tuple[list[Watch], dict]:
    data = yaml.safe_load(Path(path).read_text()) or {}
    settings = data.get("settings", {}) or {}
    watches = []
    for w in data.get("watches", []) or []:
        if w.get("enabled", True) is False:
            continue
        watches.append(Watch(
            name=w["name"],
            origin=w["origin"],
            destination=w["destination"],
            depart_from=_to_date(w["depart_from"]),
            depart_to=_to_date(w["depart_to"]) if w.get("depart_to") else None,
            adults=int(w.get("adults", 1)),
            children=int(w.get("children", 0)),
            infants=int(w.get("infants", 0)),
            cabin=w.get("cabin", "economy"),
            currency=w.get("currency", settings.get("currency", "AUD")),
            max_price=w.get("max_price"),
            max_stops=w.get("max_stops"),
            airlines=w.get("airlines", []) or [],
        ))
    return watches, settings
