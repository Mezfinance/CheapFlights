"""Send alerts. Every configured channel fires; console always prints."""
from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

import requests

from .detect import Alert
from .links import search_links

log = logging.getLogger(__name__)

TITLES = {
    "target": "Under target",
    "new_low": "New low",
    "drop": "Price drop",
    "flight_drop": "Flight got cheaper",
}


def format_alert(a: Alert) -> tuple[str, str]:
    o = a.offer
    pct = f" (-{a.drop_pct:.0f}%)" if a.drop_pct else ""
    title = f"{TITLES.get(a.kind, a.kind)}: {o.origin}->{o.destination} {o.depart_date:%a %d %b} {o.currency} {o.price:,.0f}{pct}"
    lines = [o.summary(),
             f"- total for {a.watch.party} (about {o.currency} {o.price / a.watch.passengers:,.0f} per person)",
             *[f"- {r}" for r in a.reasons]]
    if o.note:
        lines.append(f"- {o.note}")
    if o.cached:
        lines.append("- cached price: confirm it on the airline site before relying on it")
    if o.booking_url:
        lines.append(f"\nBook/check: {o.booking_url}")
    links = search_links(o.origin, o.destination, o.depart_date, a.watch.adults, a.watch.children)
    lines.append("\nCompare: " + " | ".join(f"{k}: {v}" for k, v in list(links.items())[:5]))
    return title, "\n".join(lines)


def send_all(alerts: list[Alert]) -> None:
    for a in alerts:
        title, body = format_alert(a)
        print(f"\n*** {title}\n{body}\n")
        for fn in (_ntfy, _telegram, _email):
            try:
                fn(title, body, a)
            except Exception as e:  # one broken channel must not block the others
                log.warning("notification via %s failed: %s", fn.__name__, e)


def _ntfy(title: str, body: str, a: Alert) -> None:
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        return
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    headers = {"Title": title.encode("ascii", "replace").decode(), "Tags": "airplane",
               "Priority": "high" if a.kind in ("target", "new_low") else "default"}
    if a.offer.booking_url:
        headers["Click"] = a.offer.booking_url
    requests.post(f"{server}/{topic}", data=body.encode(), headers=headers, timeout=20).raise_for_status()


def _telegram(title: str, body: str, a: Alert) -> None:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                  json={"chat_id": chat, "text": f"{title}\n\n{body}", "disable_web_page_preview": True},
                  timeout=20).raise_for_status()


def _email(title: str, body: str, a: Alert) -> None:
    host, to = os.environ.get("SMTP_HOST"), os.environ.get("ALERT_EMAIL_TO")
    if not (host and to):
        return
    msg = EmailMessage()
    msg["Subject"], msg["To"] = title, to
    msg["From"] = os.environ.get("SMTP_USER") or to
    msg.set_content(body)
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", 587)), timeout=30) as s:
        s.starttls()
        if os.environ.get("SMTP_USER"):
            s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
        s.send_message(msg)
