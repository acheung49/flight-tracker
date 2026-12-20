"""Cash fares via SearchApi.io's Google Flights engine: same Google data as SerpApi, including price
insights, used as a second source when SerpApi's monthly budget runs low.
Docs: https://www.searchapi.io/docs/google-flights-api"""
from __future__ import annotations
from datetime import datetime
import httpx
from .. import config
from ..booking import google_flights_link
from ..models import Alert, Deal, Segment
from .serpapi import _days

URL = "https://www.searchapi.io/api/v1/search"
TRAVEL_CLASS = {"economy": "economy", "premium": "premium_economy", "business": "business", "first": "first_class"}
STOPS = {0: "nonstop", 1: "one_stop_or_fewer", 2: "two_stops_or_fewer"}


def normalize_insights(pi: dict) -> dict:
    """Same shape as SerpApi: typical_price_range [low, high], price_history [[unix time, price], ...]."""
    out = {"lowest_price": pi.get("lowest_price"), "price_level": pi.get("price_level")}
    tr = pi.get("typical_price_range")
    if isinstance(tr, dict) and tr.get("low_price") is not None:
        out["typical_price_range"] = [tr["low_price"], tr.get("high_price")]
    elif isinstance(tr, list):
        out["typical_price_range"] = tr
    hist = []
    for p in pi.get("price_history") or []:
        if isinstance(p, dict) and p.get("iso_date") and p.get("price") is not None:
            try:
                ts = int(datetime.fromisoformat(p["iso_date"].replace("Z", "+00:00")).timestamp())
            except ValueError:
                continue
            hist.append([ts, p["price"]])
        elif isinstance(p, list) and len(p) == 2:
            hist.append(p)
    out["price_history"] = hist
    return out


def parse(body: dict, alert: Alert, day: str) -> list[Deal]:
    deals = []
    for f in (body.get("best_flights") or []) + (body.get("other_flights") or []) + (body.get("flights") or []):
        legs = f.get("flights", [])
        if not legs or not f.get("price"):
            continue
        segs = [Segment(l.get("flight_number", ""), l["departure_airport"]["id"], l["arrival_airport"]["id"],
                        f'{l["departure_airport"].get("date", day)} {l["departure_airport"].get("time", "")}'.strip(),
                        f'{l["arrival_airport"].get("date", day)} {l["arrival_airport"].get("time", "")}'.strip(),
                        cabin=alert.cabin, aircraft=l.get("airplane", ""),
                        duration_min=int(l.get("duration") or 0)) for l in legs]
        carriers = sorted({s.flight_number.split(" ")[0] for s in segs if s.flight_number})
        deals.append(Deal(kind="cash", key=f"cash:{day}:{'-'.join(s.flight_number for s in segs)}",
                          title=f"{segs[0].origin} → {segs[-1].destination} · {', '.join(carriers)} · {alert.cabin.title()}",
                          date=day, price_cash=float(f["price"]), currency=config.CURRENCY, cabin=alert.cabin,
                          stops=len(segs) - 1, carriers=carriers, premium_pct=100.0, segments=segs,
                          booking_url=google_flights_link(segs[0].origin, segs[-1].destination, day, alert.cabin),
                          extra={"duration_min": f.get("total_duration"), "source": "searchapi"}))
    return deals


def find_cash_deals(alert: Alert, insights: list | None = None, days: list[str] | None = None) -> list[Deal]:
    deals = []
    with httpx.Client(timeout=60) as c:
        for day in days or _days(alert):
            params = {"engine": "google_flights", "flight_type": "one_way",
                      "departure_id": alert.origin.replace(" ", ""), "arrival_id": alert.destination.replace(" ", ""),
                      "outbound_date": day, "travel_class": TRAVEL_CLASS.get(alert.cabin, "economy"),
                      "adults": alert.travelers, "currency": config.CURRENCY, "hl": "en"}
            if alert.max_stops is not None:
                params["stops"] = STOPS.get(alert.max_stops, "any")
            if alert.airline_list():
                params["included_airlines"] = ",".join(alert.airline_list())
            body = c.get(URL, params=params, headers={"Authorization": f"Bearer {config.SEARCHAPI_API_KEY}"}
                         ).raise_for_status().json()
            if insights is not None and body.get("price_insights"):
                insights.append((day, normalize_insights(body["price_insights"])))
            deals += parse(body, alert, day)
    return deals
