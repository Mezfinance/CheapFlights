"""Command line entry point.

    python -m cheapflights check            # poll every provider for every watch, alert on drops
    python -m cheapflights check --dry-run  # poll and print, but don't save or notify
    python -m cheapflights history          # cheapest price per check, per date
    python -m cheapflights links MEL DPS 2026-12-14
    python -m cheapflights providers        # which providers are switched on
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date

from . import config
from .detect import Rules, detect, record_alerts
from .links import search_links
from .notify import send_all
from .providers import ALL, ProviderError, active_providers, filter_offers
from .store import Store, now_iso

log = logging.getLogger("cheapflights")


def cmd_check(args) -> int:
    watches, settings = config.load_config(args.watches)
    providers = active_providers(args.provider)
    if not providers:
        print("No providers configured. Set SERPAPI_KEY, DUFFEL_TOKEN and/or TRAVELPAYOUTS_TOKEN "
              "(see .env.example).", file=sys.stderr)
        return 2
    rules = Rules.from_settings(settings)
    store = Store(args.db)
    run_at = now_iso()
    failures = total = 0
    try:
        for w in watches:
            days = w.dates()
            if not days:
                print(f"[{w.name}] all dates are in the past, skipping")
                continue
            offers = []
            for p in providers:
                for d in days:
                    total += 1
                    try:
                        found = filter_offers(w, p.search(w, d))
                    except (ProviderError, KeyError, ValueError) as e:
                        failures += 1
                        log.warning("[%s] %s %s failed: %s", w.name, p.name, d, e)
                        continue
                    offers.extend(found)
                    log.info("[%s] %s %s: %d offers", w.name, p.name, d, len(found))

            print(f"\n== {w.name}: {w.origin}->{w.destination} {days[0]}..{days[-1]}, "
                  f"prices are totals for {w.party} ({len(offers)} offers)")
            for o in sorted(offers, key=lambda o: o.price)[: args.top]:
                print("  " + o.summary())
            if args.dry_run or not offers:
                continue
            store.record(run_at, w.key, offers)
            alerts = detect(store, w, run_at, offers, rules)
            send_all(alerts)
            record_alerts(store, w, alerts)
    finally:
        store.close()
    if total and failures == total:
        print("Every provider call failed; see the warnings above for the reason.", file=sys.stderr)
        return 1
    return 0


def cmd_history(args) -> int:
    watches, _ = config.load_config(args.watches)
    store = Store(args.db)
    for w in watches:
        print(f"\n== {w.name}: {w.origin}->{w.destination}")
        cur = None
        for r in store.history(w.key):
            if r["depart_date"] != cur:
                cur = r["depart_date"]
                print(f"  {cur}")
            print(f"    {r['run_at'][:16]}  {r['currency']} {r['price']:,.0f}")
    store.close()
    return 0


def cmd_links(args) -> int:
    for name, url in search_links(args.origin, args.destination, date.fromisoformat(args.date), args.adults, args.children).items():
        print(f"{name:18} {url}")
    return 0


def cmd_providers(args) -> int:
    on = {p.name for p in active_providers()}
    for cls in ALL:
        print(f"{cls.name:16} {'ON ' if cls.name in on else 'off'}  needs {', '.join(cls.env_vars)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    config.load_dotenv()
    ap = argparse.ArgumentParser(prog="cheapflights", description="Flight price-drop watcher")
    ap.add_argument("--watches", default=str(config.DEFAULT_WATCHES))
    ap.add_argument("--db", default=str(config.DEFAULT_DB))
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="poll providers and alert on price drops")
    c.add_argument("--dry-run", action="store_true", help="print only; don't save or notify")
    c.add_argument("--provider", action="append", help="limit to a provider (repeatable)")
    c.add_argument("--top", type=int, default=5, help="offers to print per watch")
    c.set_defaults(fn=cmd_check)

    sub.add_parser("history", help="show price history").set_defaults(fn=cmd_history)
    sub.add_parser("providers", help="show which providers are on").set_defaults(fn=cmd_providers)

    l = sub.add_parser("links", help="print pre-filled search links")
    l.add_argument("origin"); l.add_argument("destination"); l.add_argument("date")
    l.add_argument("--adults", type=int, default=1)
    l.add_argument("--children", type=int, default=0)
    l.set_defaults(fn=cmd_links)

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(message)s")
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
