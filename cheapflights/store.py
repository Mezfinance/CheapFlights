"""SQLite price history."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from .models import Offer

SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY,
    run_at TEXT NOT NULL,
    watch_key TEXT NOT NULL,
    provider TEXT NOT NULL,
    flight_id TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    price REAL NOT NULL,
    currency TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS obs_watch_date ON observations (watch_key, depart_date, run_at);
CREATE INDEX IF NOT EXISTS obs_flight ON observations (watch_key, flight_id, run_at);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    sent_at TEXT NOT NULL,
    watch_key TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    kind TEXT NOT NULL,
    flight_id TEXT,
    price REAL NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # --- writes -----------------------------------------------------------
    def record(self, run_at: str, watch_key: str, offers: list[Offer]) -> None:
        self.db.executemany(
            "INSERT INTO observations (run_at, watch_key, provider, flight_id, depart_date, price, currency, payload)"
            " VALUES (?,?,?,?,?,?,?,?)",
            [(run_at, watch_key, o.provider, o.flight_id, o.depart_date.isoformat(), o.price,
              o.currency, json.dumps(o.to_dict())) for o in offers],
        )
        self.db.commit()

    def record_alert(self, watch_key: str, day: date, kind: str, price: float, flight_id: str | None = None) -> None:
        self.db.execute(
            "INSERT INTO alerts (sent_at, watch_key, depart_date, kind, flight_id, price) VALUES (?,?,?,?,?,?)",
            (now_iso(), watch_key, day.isoformat(), kind, flight_id, price),
        )
        self.db.commit()

    # --- reads ------------------------------------------------------------
    def previous_run(self, watch_key: str, before: str) -> str | None:
        r = self.db.execute(
            "SELECT MAX(run_at) FROM observations WHERE watch_key=? AND run_at<?", (watch_key, before)
        ).fetchone()
        return r[0]

    def cheapest_in_run(self, watch_key: str, day: date, run_at: str, live_only: bool = True) -> float | None:
        sql = "SELECT MIN(price) FROM observations WHERE watch_key=? AND depart_date=? AND run_at=?"
        if live_only:
            sql += " AND provider != 'travelpayouts'"
        return self.db.execute(sql, (watch_key, day.isoformat(), run_at)).fetchone()[0]

    def all_time_low(self, watch_key: str, day: date, before: str, live_only: bool = True) -> float | None:
        sql = "SELECT MIN(price) FROM observations WHERE watch_key=? AND depart_date=? AND run_at<?"
        if live_only:
            sql += " AND provider != 'travelpayouts'"
        return self.db.execute(sql, (watch_key, day.isoformat(), before)).fetchone()[0]

    def flight_prices_in_run(self, watch_key: str, run_at: str) -> dict[str, float]:
        rows = self.db.execute(
            "SELECT flight_id, MIN(price) FROM observations WHERE watch_key=? AND run_at=?"
            " AND provider != 'travelpayouts' GROUP BY flight_id", (watch_key, run_at)
        ).fetchall()
        return {r[0]: r[1] for r in rows}

    def last_alert_price(self, watch_key: str, day: date, kind: str, flight_id: str | None = None) -> float | None:
        r = self.db.execute(
            "SELECT price FROM alerts WHERE watch_key=? AND depart_date=? AND kind=? AND COALESCE(flight_id,'')=?"
            " ORDER BY sent_at DESC, id DESC LIMIT 1",
            (watch_key, day.isoformat(), kind, flight_id or ""),
        ).fetchone()
        return r[0] if r else None

    def history(self, watch_key: str) -> list[sqlite3.Row]:
        """Cheapest price per run per departure date."""
        return self.db.execute(
            "SELECT run_at, depart_date, MIN(price) AS price, currency FROM observations"
            " WHERE watch_key=? GROUP BY run_at, depart_date ORDER BY depart_date, run_at", (watch_key,)
        ).fetchall()
