# CLAUDE.md: context for new sessions

## What this repo is
`cheapflights`: a Python flight price-drop watcher. The user enters a route plus a
departure-date window in `watches.yaml`; `python -m cheapflights check` polls every
configured provider, stores prices in SQLite, and sends alerts (ntfy / Telegram /
email) when prices drop. It was started to hunt last-minute discounted fares
(first use case: Australia to Bali (DPS) on Jetstar, where the outbound cost about
3x the return in Dec 2026). The user's home airport is not confirmed yet: `MEL`
in `watches.yaml` is a placeholder.

## Layout
- `cheapflights/models.py`: `Watch` (one one-way leg + date window) and `Offer` (one priced itinerary). `Offer.flight_id` = hash of route+date+flight numbers, used to track a specific flight across checks.
- `cheapflights/config.py`: loads `watches.yaml` and a minimal `.env` loader (no python-dotenv).
- `cheapflights/providers/`: one module per source; `active_providers()` turns on any provider whose env vars are set.
  - `serpapi_google.py`: Google Flights via SerpApi (main coverage, includes Jetstar/AirAsia/Virgin etc.)
  - `duffel.py`: Duffel live airline fares (needs a `duffel_live_` token for real data)
  - `travelpayouts.py`: Aviasales cached prices, marked `cached=True`; excluded from drop comparisons when live data exists
  - `base.py`: `Provider._request` (timeouts + retry on 429/5xx), `filter_offers` (max_stops / airline filters)
- `cheapflights/links.py`: pre-filled search URLs (Google Flights, Skyscanner, Kayak, Jetstar, AirAsia). Airline sites are deliberately **not scraped** (bot protection + ToS).
- `cheapflights/store.py`: SQLite tables `observations` (every offer per run) and `alerts` (dedupe).
- `cheapflights/detect.py`: alert rules (`target`, `new_low`, `drop`, `flight_drop`). One merged alert per date; `record_alerts` stores every kind matched so it isn't re-sent at the same price.
- `cheapflights/notify.py`: formatting + channels. A failure in one channel never blocks the others.
- `cheapflights/cli.py`: `check [--dry-run] [--provider X]`, `history`, `links`, `providers`.
- `.github/workflows/poll.yml`: cron every 3h; DB persisted via actions/cache (restore-keys prefix) + uploaded as an artifact.
- `tests/test_cheapflights.py`: parser tests with sample API payloads + detection tests on a temp DB. Run `python -m pytest -q`.

## Conventions / gotchas
- Every leg is tracked as a one-way search on purpose (the expensive direction shouldn't hide the cheap one).
- `run_at` timestamps have microsecond precision; detection compares against the previous `run_at` for that watch.
- API cost: SerpApi = 1 call per leg per date per check. Keep date windows tight.
- No secrets in the repo: `.env` is gitignored; GitHub Actions reads repository secrets.
- User preferences: work in small steps/sections, don't run agents in parallel, update this file on every push.

## Status (2026-12-11)
- v0.1 complete: providers, storage, detection, notifications, CLI, scheduled workflow, 14 passing tests.
- Not yet verified against live APIs (no keys in the build session). The parsers follow each API's documented response shape; the first live run should be `check --dry-run -v`.
- Ideas not built: web UI for adding watches, multi-origin watches (e.g. MEL+AVV), round-trip pricing, flex "±N days" shorthand, charts of price history.
