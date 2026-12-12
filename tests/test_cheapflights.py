from datetime import date

import pytest

from cheapflights.detect import Rules, detect, record_alerts
from cheapflights.models import Offer, Watch
from cheapflights.notify import format_alert
from cheapflights.providers import duffel, serpapi_google, travelpayouts
from cheapflights.providers.base import filter_offers
from cheapflights.store import Store

D = date(2026, 12, 14)


@pytest.fixture
def watch():
    return Watch(name="t", origin="mel", destination="dps", depart_from=D, adults=2)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "p.db")
    yield s
    s.close()


def offer(price, flight="JQ35", day=D, cached=False):
    return Offer("google_flights", "MEL", "DPS", day, price, "AUD", ["Jetstar"], [flight],
                 depart_time=f"{day}T06:05", cached=cached)


# --- models ---------------------------------------------------------------
def test_watch_dates_skip_past(watch):
    w = Watch("w", "MEL", "DPS", date(2026, 12, 10), date(2026, 12, 13))
    assert w.dates(today=date(2026, 12, 12)) == [date(2026, 12, 12), date(2026, 12, 13)]
    assert watch.origin == "MEL" and watch.dates(today=D) == [D]


def test_watch_rejects_backwards_range():
    with pytest.raises(ValueError):
        Watch("w", "MEL", "DPS", date(2026, 12, 14), date(2026, 12, 13))


# --- parsers --------------------------------------------------------------
def test_parse_serpapi(watch):
    data = {
        "search_metadata": {"google_flights_url": "https://g/f"},
        "price_insights": {"price_level": "low", "typical_price_range": [600, 900]},
        "best_flights": [{"price": 412, "total_duration": 375, "flights": [
            {"airline": "Jetstar", "flight_number": "JQ 35",
             "departure_airport": {"id": "MEL", "time": "2026-12-14 06:05"},
             "arrival_airport": {"id": "DPS", "time": "2026-12-14 10:20"}}]}],
        "other_flights": [{"price": 530, "flights": [
            {"airline": "AirAsia", "flight_number": "QZ 1", "departure_airport": {"time": "2026-12-14 09:00"},
             "arrival_airport": {"time": "2026-12-14 12:00"}},
            {"airline": "AirAsia", "flight_number": "QZ 2", "departure_airport": {"time": "2026-12-14 13:00"},
             "arrival_airport": {"time": "2026-12-14 15:00"}}]}],
    }
    out = serpapi_google.parse(data, watch, D)
    assert [o.price for o in out] == [412, 530]
    assert out[0].flight_numbers == ["JQ35"] and out[0].stops == 0
    assert out[0].depart_time == "2026-12-14T06:05" and out[0].booking_url == "https://g/f"
    assert "low" in out[0].note
    assert out[1].stops == 1


def test_parse_duffel(watch):
    data = {"data": {"offers": [{"total_amount": "455.20", "total_currency": "AUD", "slices": [{
        "duration": "PT6H15M", "segments": [{
            "marketing_carrier": {"name": "Jetstar", "iata_code": "JQ"},
            "marketing_carrier_flight_number": "35",
            "departing_at": "2026-12-14T06:05:00", "arriving_at": "2026-12-14T10:20:00"}]}]}]}}
    [o] = duffel.parse(data, watch, D)
    assert o.price == 455.20 and o.flight_numbers == ["JQ35"] and o.duration_min == 375


def test_parse_travelpayouts_filters_by_day_and_scales_by_adults(watch):
    rows = [
        {"departure_at": "2026-12-14T06:05:00+11:00", "price": 200, "airline": "JQ",
         "flight_number": "35", "transfers": 0, "link": "/search/x"},
        {"departure_at": "2026-12-15T06:05:00+11:00", "price": 150, "airline": "JQ"},
    ]
    [o] = travelpayouts.parse(rows, watch, D)
    assert o.price == 400 and o.cached and o.booking_url.startswith("https://www.aviasales.com")


def test_filter_offers_by_stops_and_airline():
    w = Watch("w", "MEL", "DPS", D, max_stops=0, airlines=["jq"])
    a, b = offer(300, "JQ35"), offer(200, "QZ1")
    b.airlines = ["AirAsia"]
    c = offer(100, "JQ37"); c.stops = 1
    assert filter_offers(w, [a, b, c]) == [a]


# --- detection ------------------------------------------------------------
def run(store, watch, run_at, offers, rules=Rules()):
    store.record(run_at, watch.key, offers)
    alerts = detect(store, watch, run_at, offers, rules)
    record_alerts(store, watch, alerts)
    return alerts


def test_first_run_no_alerts(store, watch):
    assert run(store, watch, "2026-12-11T00:00", [offer(600)]) == []


def test_drop_then_new_low(store, watch):
    run(store, watch, "2026-12-11T00:00", [offer(600)])
    [a] = run(store, watch, "2026-12-11T03:00", [offer(450)])
    assert a.kind == "new_low" and a.previous == 600 and round(a.drop_pct) == 25
    # price creeps back up, then drops again but not below the low: plain drop
    run(store, watch, "2026-12-11T06:00", [offer(560)])
    [a] = run(store, watch, "2026-12-11T09:00", [offer(500)])
    assert a.kind == "drop" and a.previous == 560


def test_small_drop_ignored(store, watch):
    run(store, watch, "2026-12-11T00:00", [offer(600)])
    assert run(store, watch, "2026-12-11T03:00", [offer(590)]) == []


def test_target_alerts_once_until_lower(store):
    w = Watch("t", "MEL", "DPS", D, max_price=500)
    [a] = run(store, w, "2026-12-11T00:00", [offer(480)])
    assert a.kind == "target"
    assert run(store, w, "2026-12-11T03:00", [offer(480)]) == []
    [a] = run(store, w, "2026-12-11T06:00", [offer(470)])
    assert a.kind == "target"


def test_target_and_new_low_merge_into_one_alert(store):
    w = Watch("t", "MEL", "DPS", D, max_price=500)
    run(store, w, "2026-12-11T00:00", [offer(700)])
    [a] = run(store, w, "2026-12-11T03:00", [offer(420)])
    assert a.kinds == ["target", "new_low", "drop"] and a.previous == 700
    assert len(a.reasons) == 3


def test_specific_flight_drop(store, watch):
    run(store, watch, "2026-12-11T00:00", [offer(300, "QZ1"), offer(800, "JQ35")])
    alerts = run(store, watch, "2026-12-11T03:00", [offer(300, "QZ1"), offer(500, "JQ35")])
    assert [a.kind for a in alerts] == ["flight_drop"]
    assert alerts[0].offer.flight_numbers == ["JQ35"]


def test_cached_offers_ignored_when_live_present(store, watch):
    run(store, watch, "2026-12-11T00:00", [offer(600)])
    alerts = run(store, watch, "2026-12-11T03:00", [offer(600), offer(100, "XX1", cached=True)])
    assert alerts == []


def test_format_alert_has_links(store, watch):
    run(store, watch, "2026-12-11T00:00", [offer(600)])
    [a] = run(store, watch, "2026-12-11T03:00", [offer(450)])
    title, body = format_alert(a)
    assert "MEL->DPS" in title and "-25%" in title
    assert "jetstar.com" in body and "skyscanner" in body


# --- Google Flights direct ------------------------------------------------
from pathlib import Path

from cheapflights.providers import ProviderError
from cheapflights.providers.google_direct import _dt, parse_html

FIXTURE = Path(__file__).parent / "fixtures" / "google_mel_dps_2026-12-14.html"


def test_google_parse_real_page(watch):
    """Fixture is a trimmed real response: MEL->DPS, Mon 14 Dec 2026, 2 adults."""
    out = parse_html(FIXTURE.read_text(), watch, D, url="https://g")
    assert len(out) == 10  # 11 itineraries, one has no price
    cheapest = out[0]
    assert (cheapest.price, cheapest.flight_numbers, cheapest.airlines) == (1471, ["OD5336"], ["Batik Air"])
    jq33 = next(o for o in out if o.flight_numbers == ["JQ33"])
    assert jq33.price == 1630 and jq33.depart_time == "2026-12-14T16:00" and jq33.stops == 0
    conn = next(o for o in out if o.stops == 1)
    assert conn.flight_numbers == ["JQ974", "JQ106"]
    assert all(o.booking_url == "https://g" and not o.cached for o in out)


def test_google_time_parts():
    assert _dt([2026, 12, 14], [7]) == "2026-12-14T07:00"
    assert _dt([2026, 12, 14], [None, 20]) == "2026-12-14T00:20"
    assert _dt(None, [7]) is None


def test_google_blocked_page_raises(watch):
    with pytest.raises(ProviderError, match="consent"):
        parse_html("<html>Before you continue to Google: consent</html>", watch, D)


def test_google_no_flights(watch):
    html = '<script class="ds:1">AF_initDataCallback({data:null, errorHasStatus: true, x});</script>'
    assert parse_html(html, watch, D) == []


def test_google_bot_check_page_named(watch):
    html = "<html><title>Verifying...</title>Verifying your request... /sgsync</html>"
    with pytest.raises(ProviderError, match="bot check"):
        parse_html(html, watch, D)


# --- passengers -----------------------------------------------------------
from cheapflights.links import search_links


def test_family_watch():
    w = Watch("f", "MEL", "DPS", D, adults=2, children=3)
    assert w.passengers == 5 and w.party == "2 adults, 3 children"
    assert w.key.endswith("-2+3c-economy")
    assert Watch("a", "MEL", "DPS", D, adults=2).key.endswith("-2-economy")  # adults-only key unchanged


def test_passenger_limits():
    with pytest.raises(ValueError):
        Watch("x", "MEL", "DPS", D, adults=2, children=8)
    with pytest.raises(ValueError):
        Watch("x", "MEL", "DPS", D, adults=1, infants=2)


def test_links_include_children():
    links = search_links("MEL", "DPS", D, adults=2, children=3)
    assert "childrenv2=8%7C8%7C8" in links["Skyscanner"]
    assert "2adults/children-8-8-8" in links["Kayak"]
    assert "adult=2&child=3" in links["Jetstar"]


def test_alert_shows_per_person(store):
    w = Watch("f", "MEL", "DPS", D, adults=2, children=3)
    run(store, w, "2026-12-11T00:00", [offer(4000)])
    [a] = run(store, w, "2026-12-11T03:00", [offer(3000)])
    _, body = format_alert(a)
    assert "total for 2 adults, 3 children (about AUD 600 per person)" in body
