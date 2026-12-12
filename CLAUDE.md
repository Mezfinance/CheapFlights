# CLAUDE.md: context for new sessions

## What this repo is
`cheapflights`: a Python flight price-drop watcher. The user enters a route plus a
departure-date window in `watches.yaml`; `python -m cheapflights check` polls every
configured provider, stores prices in SQLite, and sends alerts (ntfy / Telegram /
email) when prices drop. It was started to hunt last-minute discounted fares
(first use case: Australia to Bali (DPS) on Jetstar, where the outbound cost about
3x the return in Dec 2026). The user's home airport is Melbourne (`MEL`), confirmed
2026-12-12.

## Layout
- `cheapflights/models.py`: `Watch` (one one-way leg + date window + party: `adults`, `children` 2-11, `infants` on lap; prices are always totals for the whole party, `Watch.passengers`/`party` for per-person display) and `Offer` (one priced itinerary). `Offer.flight_id` = hash of route+date+flight numbers, used to track a specific flight across checks.
- `cheapflights/config.py`: loads `watches.yaml` and a minimal `.env` loader (no python-dotenv).
- `cheapflights/providers/`: one module per source; `active_providers()` turns on any provider whose env vars are set.
  - `google_direct.py`: **primary source, no key.** Fetches google.com/travel/flights directly. Uses `fast-flights` (`create_query` for the protobuf `tfs` param, `fetch_flights_html` for a browser-impersonating fetch) but parses the page itself (`parse_html` / `parse_payload`): the library's parser crashes on unpriced itineraries and drops flight numbers. Payload layout: blocks `payload[2][0]` (best) and `payload[3][0]` (other); itinerary `[0]` = [carrier, names, segments, origin, date, time, dest, date, time, minutes]; price `[1][0][1]`; segment `[22]` = [carrier, number]. Fetches with its own `primp.Client(timeout=GOOGLE_TIMEOUT_SECONDS=30)` because `fast_flights.fetch_flights_html` has no timeout and hung on the user's Mac. Spaces requests `GOOGLE_DELAY_SECONDS` (4) apart and retries `GOOGLE_RETRIES` (1) times when Google serves its "Verifying..." JavaScript bot check (`/sgsync` redirect, ~84 KB page, seen 1 in 4-7 searches, random dates). We do NOT solve that check (no circumvention); the date is skipped until the next hourly run. `payload[5]` looks like price-insight numbers (lowest / typical / range) but is not decoded yet.
  - `serpapi_google.py`: Google Flights via SerpApi, paid fallback only if direct fetching gets blocked
  - `duffel.py`: Duffel live airline fares (needs a `duffel_live_` token for real data)
  - `travelpayouts.py`: Aviasales cached prices, marked `cached=True`; excluded from drop comparisons when live data exists
  - `base.py`: `Provider._request` (timeouts + retry on 429/5xx), `filter_offers` (max_stops / airline filters)
- `cheapflights/links.py`: pre-filled search URLs (Google Flights, Skyscanner, Kayak, Jetstar, AirAsia). Airline sites are deliberately **not scraped** (bot protection + ToS).
- `cheapflights/store.py`: SQLite tables `observations` (every offer per run) and `alerts` (dedupe).
- `cheapflights/detect.py`: alert rules (`target`, `new_low`, `drop`, `flight_drop`). One merged alert per date; `record_alerts` stores every kind matched so it isn't re-sent at the same price.
- `cheapflights/notify.py`: formatting + channels. A failure in one channel never blocks the others.
- `cheapflights/cli.py`: `check [--dry-run] [--provider X]`, `history`, `links`, `providers`.
- `scripts/mac-schedule.sh`: **how the user runs it**: installs a launchd agent (`com.cheapflights.check`, hourly + on wake) on their Mac; `uninstall` removes it. Logs to `data/check.log`.
- `.github/workflows/poll.yml`: schedule **disabled** (manual dispatch only) because the Mac runs it; re-enable the cron to move polling to GitHub. When on: DB persisted via actions/cache (restore-keys prefix) + uploaded as an artifact.
- `tests/test_cheapflights.py`: parser tests with sample API payloads + detection tests on a temp DB. Run `python -m pytest -q`.
- `tests/fixtures/google_mel_dps_2026-12-14.html`: trimmed **real** Google response (MEL->DPS, 14 Dec 2026, 2 adults). If Google changes format, capture a new page and update the fixture + parser.

## Conventions / gotchas
- Every leg is tracked as a one-way search on purpose (the expensive direction shouldn't hide the cheap one).
- `run_at` timestamps have microsecond precision; detection compares against the previous `run_at` for that watch.
- Google direct = 1 search per leg per date per check, ~5s apart. Free, but Google may block datacenter IPs (GitHub runners); fallbacks are running locally, `GOOGLE_PROXY`, or `SERPAPI_KEY`.
- **Personal use only (user decision, 2026-12-12).** Not a commercial product. Keep Google fetching low-volume and polite; do NOT add CAPTCHA solvers, rotating proxy pools or other block-circumvention. Context: Google v. SerpApi (N.D. Cal., filed Dec 2025) targets exactly that conduct; Google's DMCA claims were dismissed Jul 2026, amended complaint filed Aug 2026, outcome pending.
- No secrets in the repo: `.env` is gitignored; GitHub Actions reads repository secrets.
- User preferences: work in small steps/sections, don't run agents in parallel, update this file on every push.

## Status (2026-12-12)
- v0.2: added keyless direct Google Flights provider.
- v0.4: children/infants support in every provider, links and alerts. 23 passing tests.
- v0.3: user runs the check hourly on their Mac via `scripts/mac-schedule.sh`; GitHub schedule turned off. Not yet confirmed installed on the Mac.
- Mac setup issues fixed: (1) fast-flights 3.1 imports `typing_extensions` without declaring it, so it's now in requirements.txt; (2) runs hung because the library fetch had no timeout, now 30s. Awaiting the user's next dry-run on the Mac.
- **Party is 2 adults + 3 children (all aged 2-11), confirmed 2026-12-12.** Live family totals MEL->DPS 13-16 Dec: $3,560 (TransNusa 8B19 Sun 13) to $3,863 (Jetstar JQ33/35/43). `max_price` is commented out pending the user's choice. Changing the party changes `Watch.key`, so history starts fresh for the new party.
- ntfy phone notifications confirmed working by the user (2026-12-12). The topic lives only in the Mac's `.env` (never commit it).
- Google direct **verified live** from the build container on 2026-12-12: MEL->DPS 12-18 Dec, 2 adults, all 7 dates returned 9-10 itineraries each (after adding the retry). Cheapest seen: JQ35 Tue 15 Dec $1,426; TransNusa 8B19 Sun 13 Dec $1,322 (totals for 2).
- SerpApi / Duffel / Travelpayouts parsers are still unverified against live responses (no keys).
- Not yet verified: whether Google blocks GitHub Actions runner IPs.
- Ideas not built: decode Google price insights (`payload[5]`), web UI for adding watches, multi-origin watches (e.g. MEL+AVV), round-trip pricing, flex "±N days" shorthand, charts of price history.
