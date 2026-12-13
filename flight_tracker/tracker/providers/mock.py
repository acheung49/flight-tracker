"""Sample data so the app runs end-to-end before any API keys are added."""
from __future__ import annotations
import hashlib
import random
from datetime import date, timedelta
from ..booking import award_link, google_flights_link
from ..models import Alert, Deal, Segment


def _rng(*parts) -> random.Random:
    return random.Random(int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16))


def _days(alert: Alert):
    d0, d1 = date.fromisoformat(alert.start_date), date.fromisoformat(alert.end_date)
    for i in range((d1 - d0).days + 1):
        yield (d0 + timedelta(days=i)).isoformat()


def mock_award_deals(alert: Alert) -> list[Deal]:
    o = alert.origin.split(",")[0].strip().upper()
    d = alert.destination.split(",")[0].strip().upper()
    options = [  # program, carriers, stops, points, taxes, premium %
        ("aeroplan", ["UA"], 0, 88000, 59.0, 100.0),
        ("united", ["UA"], 0, 150000, 5.6, 100.0),
        ("alaska", ["CX"], 1, 70000, 120.0, 100.0),
        ("flyingblue", ["AF", "KL"], 1, 145000, 310.0, 100.0),
        ("american", ["JL", "AA"], 1, 80000, 45.0, 62.0),
        ("lifemiles", ["NH"], 1, 87000, 30.0, 100.0),
        ("virginatlantic", ["DL"], 1, 175000, 380.0, 88.0),
    ]
    deals = []
    for day in _days(alert):
        r = _rng(o, d, day)
        for prog, carriers, stops, pts, tax, prem in r.sample(options, k=3):
            hub = {"CX": "HKG", "NH": "NRT", "JL": "HND", "AF": "CDG", "KL": "AMS", "DL": "SEA", "AA": "DFW"}.get(carriers[0], "")
            segs = ([Segment(f"{carriers[0]}{r.randint(10, 999)}", o, d, f"{day}T13:05", f"{day}T09:40", 6100, alert.cabin)]
                    if stops == 0 else
                    [Segment(f"{carriers[0]}{r.randint(10, 999)}", o, hub, f"{day}T08:00", f"{day}T11:30", 1200,
                             alert.cabin if prem == 100 else "economy"),
                     Segment(f"{carriers[-1]}{r.randint(10, 999)}", hub, d, f"{day}T15:00", f"{day}T11:00", 6000, alert.cabin)])
            deals.append(Deal(
                kind="award", key=f"mock-award:{prog}:{o}{d}:{day}", title=f"{o} → {d} · {prog} · {alert.cabin.title()}",
                date=day, price_points=pts, price_cash=tax, program=prog, cabin=alert.cabin, stops=stops,
                carriers=carriers, premium_pct=prem, seats_left=r.randint(1, 4), segments=segs,
                booking_url=award_link(prog, o, d, day, alert.travelers), extra={"sample": True}))
    return deals


def mock_cash_deals(alert: Alert) -> list[Deal]:
    o = alert.origin.split(",")[0].strip().upper()
    d = alert.destination.split(",")[0].strip().upper()
    deals = []
    for day in _days(alert):
        r = _rng("cash", o, d, day)
        for airline, stops in [("UA", 0), ("CX", 1), ("DL", 1)]:
            price = r.randint(380, 1100)
            hub = {"CX": "HKG", "DL": "ICN"}.get(airline, "")
            segs = ([Segment(f"{airline}{r.randint(10, 999)}", o, d, f"{day} 11:20", f"{day} 20:45", cabin=alert.cabin)] if stops == 0 else
                    [Segment(f"{airline}{r.randint(10, 999)}", o, hub, f"{day} 08:10", f"{day} 11:55", cabin=alert.cabin),
                     Segment(f"{airline}{r.randint(10, 999)}", hub, d, f"{day} 14:30", f"{day} 23:05", cabin=alert.cabin)])
            deals.append(Deal(kind="cash", key=f"mock-cash:{airline}:{o}{d}:{day}", title=f"{o} → {d} · {airline} · Economy",
                              segments=segs, date=day, price_cash=float(price), cabin=alert.cabin, stops=stops, carriers=[airline],
                              premium_pct=100.0, booking_url=google_flights_link(o, d, day, alert.cabin),
                              extra={"sample": True}))
    return deals


def mock_insights(alert: Alert, deals: list[Deal]) -> list[tuple[str, dict]]:
    """Sample Google-style price insights: today's price reads as a bit high, with a dip 3 weeks ago."""
    import time
    if not deals:
        return []
    day = min(d.date for d in deals)
    low = min(d.price_cash for d in deals)
    now = int(time.time())
    hist = [[now - (60 - i) * 86400, round(low * (0.8 + 0.25 * abs(((i * 7) % 20) - 10) / 10))] for i in range(60)]
    return [(day, {"lowest_price": low, "price_level": "high",
                   "typical_price_range": [round(low * 0.72), round(low * 0.88)], "price_history": hist})]


def mock_hotel_deals(alert: Alert) -> list[Deal]:
    from .serpapi import CITY, stay_dates
    d = alert.destination.split(",")[0].strip().upper()
    city = alert.hotel_city or CITY.get(d, d)
    check_in, check_out = stay_dates(alert)
    r = _rng("hotel", d, check_in)
    names = [f"{city} {n}" for n in ["Riverside Hotel", "Grand Plaza", "Old Town Suites", "Bay Resort", "Central Inn"]]
    return [Deal(kind="hotel", key=f"mock-hotel:{n}:{check_in}", title=n, date=check_in,
                 price_cash=float(r.randint(120, 420)), extra={"rating": round(r.uniform(3.6, 4.9), 1), "sample": True},
                 booking_url="https://www.google.com/travel/hotels")
            for n in names]
