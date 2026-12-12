# CheapFlights

Watch specific flights across aggregators and get a push notification when the price drops.

Built for last-minute hunting: tell it the route and a window of departure dates
(e.g. "Melbourne to Bali, any day this week"), and it polls on a schedule, keeps a
price history, and alerts you when a fare falls.

## What it checks

| Source | What it gives | Key |
|---|---|---|
| **Google Flights** (fetched directly) | Nearly every airline on a route: Jetstar, Virgin, Qantas, Batik, TransNusa, Garuda, AirAsia, Scoot... with flight numbers, so individual flights can be tracked | none, always on |
| **Google Flights** (via SerpApi) | Paid fallback if Google starts blocking direct fetches | `SERPAPI_KEY` |
| **Duffel** | Live bookable fares straight from airline systems | `DUFFEL_TOKEN` |
| **Travelpayouts** (Aviasales) | Free cached prices from other people's recent searches. Used as a hint only, never as the basis for a drop alert when live prices exist | `TRAVELPAYOUTS_TOKEN` |

Airline websites (Jetstar, AirAsia, etc.) are not scraped: they use bot protection and
their terms prohibit it. Their fares still arrive through Google Flights, and every
alert includes pre-filled links to Jetstar, AirAsia, Skyscanner, Kayak and Google
Flights so you can confirm and book direct.

## Alerts

One notification per departure date per check, listing every reason that fired:

- **target**: cheapest fare is at or under your `max_price`
- **new_low**: lowest price seen for that date
- **drop**: cheapest fare fell vs the previous check (default ≥5% and ≥$20)
- **flight_drop**: a specific flight (e.g. JQ35) fell ≥15%, even if it isn't the cheapest option

The same price is never announced twice. Channels: [ntfy](https://ntfy.sh) push
(easiest: install the app and subscribe to a hard-to-guess topic), Telegram, email.

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env        # add NTFY_TOPIC for phone alerts; no API keys required
# edit watches.yaml: set your origin airport and dates
python -m cheapflights providers
python -m cheapflights check --dry-run
python -m cheapflights check
python -m cheapflights history
python -m cheapflights links MEL DPS 2026-12-14 --adults 2
```

## Run it hourly on a Mac

```bash
git clone -b claude/nice-noether-fpxvn9 https://github.com/Mezfinance/CheapFlights.git ~/CheapFlights
cd ~/CheapFlights
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo "NTFY_TOPIC=your-topic-name" > .env
.venv/bin/python -m cheapflights check --dry-run
./scripts/mac-schedule.sh
```

The script installs a launchd job that runs `check` every hour (and on wake if the
Mac was asleep). Logs go to `data/check.log`; remove it with
`./scripts/mac-schedule.sh uninstall`.

## Or run it on GitHub Actions (schedule currently off)

`.github/workflows/poll.yml` runs `check` every hour on GitHub Actions and keeps
the price history in the Actions cache. Add your keys under
**Settings → Secrets and variables → Actions** (same names as `.env.example`), then
trigger it once from the Actions tab.

**About direct Google fetching.** It reads the same page your browser gets, using
the open-source `fast-flights` library to build the query and our own parser for
the results. Searches are spaced a few seconds apart. Google occasionally serves an
interstitial page instead of results; the provider retries once with a fresh
session, which cleared it in testing. Google can change its page format or block
datacenter IPs (GitHub runners) at any time. If that happens: run `check` from your
own computer, set `GOOGLE_PROXY`, or add a `SERPAPI_KEY` as a paid fallback.
Google's terms don't permit automated access, so keep the volume personal-scale.

## On the last-minute thesis

Airline pricing systems usually push fares *up* in the final days, because late
bookers tend to be business or urgent travellers. Genuine late drops do happen
(a flight that's selling badly, a fare sale like Jetstar's, a competitor matching),
but they're unpredictable and short-lived. A watcher that checks every few hours
and pings your phone is the practical way to catch them. The `history` command
shows whether a route actually behaves this way over time.

Other angles worth adding to a watch when one direction is expensive:

- nearby origins (e.g. MEL and AVV, or SYD and BNE) and other carriers (AirAsia, Batik, Virgin)
- one-stop routings via SIN/KUL, which are often cheaper than direct in peak periods
- shifting the date window by a day or two; the outbound peak is usually concentrated on a few days
