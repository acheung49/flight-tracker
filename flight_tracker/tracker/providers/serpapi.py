"""Cash fares and hotels via SerpApi's Google Flights / Google Hotels engines.
Docs: https://serpapi.com/google-flights-api , https://serpapi.com/google-hotels-api"""
from __future__ import annotations
from datetime import date, timedelta
import httpx
from .. import config
from ..booking import google_flights_link
from ..models import Alert, Deal, Segment

URL = "https://serpapi.com/search.json"
TRAVEL_CLASS = {"economy": 1, "premium": 2, "business": 3, "first": 4}
# Airport code -> city name for hotel searches. Extend as needed.
CITY = {"SFO": "San Francisco", "SJC": "San Jose", "LAX": "Los Angeles", "JFK": "New York", "EWR": "New York",
        "PVG": "Shanghai", "SHA": "Shanghai", "NRT": "Tokyo", "HND": "Tokyo", "HKG": "Hong Kong",
        "DAD": "Da Nang", "SGN": "Ho Chi Minh City", "HAN": "Hanoi", "OAK": "Oakland",
        "BKK": "Bangkok", "LHR": "London", "CDG": "Paris", "SIN": "Singapore", "ICN": "Seoul", "TPE": "Taipei"}


def _days(alert: Alert, limit: int = 7):
    d0, d1 = date.fromisoformat(alert.start_date), date.fromisoformat(alert.end_date)
    n = min((d1 - d0).days + 1, limit)  # each date is one paid search
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def find_cash_deals(alert: Alert, insights: list | None = None, days: list[str] | None = None) -> list[Deal]:
    """insights, if given, collects (date, Google price_insights) pairs that come back with each search."""
    if not config.SERPAPI_API_KEY:
        from .mock import mock_cash_deals, mock_insights
        deals = mock_cash_deals(alert)
        if insights is not None:
            insights.extend(mock_insights(alert, deals))
        return deals
    deals = []
    with httpx.Client(timeout=60) as c:
        for day in days or _days(alert):
            params = {"engine": "google_flights", "departure_id": alert.origin.replace(" ", ""),
                      "arrival_id": alert.destination.replace(" ", ""), "outbound_date": day, "type": 2,
                      "travel_class": TRAVEL_CLASS.get(alert.cabin, 1), "adults": alert.travelers,
                      "currency": config.CURRENCY, "hl": "en", "api_key": config.SERPAPI_API_KEY}
            if alert.max_stops is not None:
                params["stops"] = {0: 1, 1: 2, 2: 3}.get(alert.max_stops, 0)
            if alert.airline_list():
                params["include_airlines"] = ",".join(alert.airline_list())
            body = c.get(URL, params=params).raise_for_status().json()
            if insights is not None and body.get("price_insights"):
                insights.append((day, body["price_insights"]))
            for f in body.get("best_flights", []) + body.get("other_flights", []):
                legs = f.get("flights", [])
                if not legs:
                    continue
                segs = [Segment(l.get("flight_number", ""), l["departure_airport"]["id"], l["arrival_airport"]["id"],
                                l["departure_airport"].get("time", ""), l["arrival_airport"].get("time", ""),
                                cabin=alert.cabin, aircraft=l.get("airplane", ""),
                        duration_min=int(l.get("duration") or 0)) for l in legs]
                carriers = sorted({s.flight_number.split(" ")[0] for s in segs if s.flight_number})
                deals.append(Deal(kind="cash", key=f"cash:{day}:{'-'.join(s.flight_number for s in segs)}",
                                  title=f"{segs[0].origin} → {segs[-1].destination} · {', '.join(carriers)} · {alert.cabin.title()}",
                                  date=day, price_cash=float(f.get("price") or 0), currency=config.CURRENCY,
                                  cabin=alert.cabin, stops=len(segs) - 1, carriers=carriers, premium_pct=100.0,
                                  segments=segs, booking_url=google_flights_link(segs[0].origin, segs[-1].destination, day, alert.cabin),
                                  extra={"duration_min": f.get("total_duration")}))
    return deals


def stay_dates(alert: Alert) -> tuple[str, str]:
    check_in = alert.hotel_check_in or alert.start_date
    check_out = alert.hotel_check_out or (date.fromisoformat(alert.end_date) + timedelta(days=1)).isoformat()
    return check_in, check_out


def find_hotel_deals(alert: Alert) -> list[Deal]:
    if not config.SERPAPI_API_KEY:
        from .mock import mock_hotel_deals
        return mock_hotel_deals(alert)
    code = alert.destination.split(",")[0].strip().upper()
    check_in, check_out = stay_dates(alert)
    city = alert.hotel_city or CITY.get(code, code)
    params = {"engine": "google_hotels", "q": f"hotels in {city}", "check_in_date": check_in,
              "check_out_date": check_out, "adults": alert.travelers, "currency": config.CURRENCY,
              "sort_by": 3, "hl": "en", "api_key": config.SERPAPI_API_KEY}
    if alert.hotel_max_nightly:
        params["max_price"] = int(alert.hotel_max_nightly)
    if alert.hotel_min_rating:
        params["rating"] = 9 if alert.hotel_min_rating >= 4.5 else 8 if alert.hotel_min_rating >= 4.0 else 7
    body = httpx.get(URL, params=params, timeout=60).raise_for_status().json()
    deals = []
    for p in body.get("properties", []):
        rate = (p.get("rate_per_night") or {}).get("extracted_lowest")
        if rate is None:
            continue
        deals.append(Deal(kind="hotel", key=f"hotel:{p.get('property_token') or p.get('name')}:{check_in}",
                          title=p.get("name", "Hotel"), date=check_in, price_cash=float(rate), currency=config.CURRENCY,
                          booking_url=p.get("link") or "https://www.google.com/travel/hotels",
                          extra={"rating": p.get("overall_rating"), "reviews": p.get("reviews"),
                                 "class": p.get("extracted_hotel_class")}))
    return deals
