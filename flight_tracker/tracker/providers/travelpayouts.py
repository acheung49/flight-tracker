"""Cached cash fares from Travelpayouts (Aviasales Data API). Free with an affiliate account.

These are NOT live prices: they're the cheapest tickets Aviasales users found in roughly the last
48 hours (kept up to 7 days), economy only. The tracker shows them marked "cached", never emails
about them, and uses them mainly to fill route history between paid searches.
Docs: https://support.travelpayouts.com/hc/en-us/articles/203956163-Aviasales-Data-API"""
from __future__ import annotations
from datetime import date
import httpx
from .. import config
from ..booking import google_flights_link
from ..models import Alert, Deal, Segment
from .places import place

BASE = "https://api.travelpayouts.com/aviasales/v3"


def supports(alert: Alert) -> bool:
    return bool(config.TRAVELPAYOUTS_TOKEN) and alert.kind == "cash" and alert.cabin == "economy"


def _get(path: str, params: dict) -> dict:
    r = httpx.get(f"{BASE}/{path}", params={"currency": config.CURRENCY.lower(), "market": config.TRAVELPAYOUTS_MARKET,
                                            **params},
                  headers={"X-Access-Token": config.TRAVELPAYOUTS_TOKEN, "Accept-Encoding": "gzip, deflate"}, timeout=30)
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise RuntimeError(body.get("error") or "Travelpayouts error")
    return body


def _months(start: str, end: str) -> list[str]:
    d, last, out = date.fromisoformat(start).replace(day=1), date.fromisoformat(end), []
    while d <= last and len(out) < 3:
        out.append(d.strftime("%Y-%m"))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def to_deal(t: dict, alert: Alert) -> Deal | None:
    if not t.get("price") or not t.get("departure_at"):
        return None
    day = t["departure_at"][:10]
    o, d = t.get("origin_airport") or t.get("origin", ""), t.get("destination_airport") or t.get("destination", "")
    fn = f"{t.get('airline', '')} {t.get('flight_number', '')}".strip()
    seg = Segment(fn, o, d, t["departure_at"].replace("T", " ")[:16], "", cabin="economy")
    return Deal(kind="cash", key=f"tp:{day}:{fn}:{t.get('transfers', 0)}",
                title=f"{o} → {d} · {t.get('airline', '')} · Economy", date=day, price_cash=float(t["price"]),
                currency=config.CURRENCY, cabin="economy", stops=int(t.get("transfers") or 0),
                carriers=[t["airline"]] if t.get("airline") else [], premium_pct=100.0, segments=[seg],
                booking_url=google_flights_link(o, d, day, "economy"),
                extra={"source": "travelpayouts", "cached": True, "duration_min": t.get("duration")})


def find_cash_deals(alert: Alert) -> list[Deal]:
    """Cheapest cached ticket per departure date, for the alert's dates."""
    deals = []
    for month in _months(alert.start_date, alert.end_date):
        params = {"origin": place(alert.origin), "destination": place(alert.destination), "departure_at": month,
                  "one_way": "true", "sorting": "price", "limit": 100}
        if alert.max_stops == 0:
            params["direct"] = "true"
        for t in _get("prices_for_dates", params).get("data") or []:
            deal = to_deal(t, alert)
            if deal and alert.start_date <= deal.date <= alert.end_date \
                    and (alert.max_stops is None or deal.stops <= alert.max_stops):
                deals.append(deal)
    return deals


def cheapest_by_month(alert: Alert) -> list[tuple[str, float]]:
    """(departure date, price) of the cheapest cached ticket in each month ahead. One request."""
    params = {"origin": place(alert.origin), "destination": place(alert.destination), "group_by": "month"}
    if alert.max_stops == 0:
        params["direct"] = "true"
    data = _get("grouped_prices", params).get("data") or {}
    out = []
    for t in data.values() if isinstance(data, dict) else data:
        if t.get("price") and t.get("departure_at"):
            out.append((t["departure_at"][:10], float(t["price"])))
    return sorted(out)
