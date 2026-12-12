"""seats.aero Pro (personal) API client: cached award availability.
Docs: https://developers.seats.aero/reference"""
from __future__ import annotations
import httpx
from .. import config
from ..booking import award_link
from ..models import Alert, Deal, Segment

BASE = "https://seats.aero/partnerapi"
CABIN_PREFIX = {"economy": "Y", "premium": "W", "business": "J", "first": "F"}


def _cabins_at_or_above(cabin: str) -> list[str]:
    order = ["economy", "premium", "business", "first"]
    return order[order.index(cabin):]


def search(alert: Alert, client: httpx.Client | None = None) -> list[dict]:
    """Return raw availability objects (with trips) for an alert, following pagination."""
    params = {
        "origin_airport": alert.origin.replace(" ", ""),
        "destination_airport": alert.destination.replace(" ", ""),
        "start_date": alert.start_date,
        "end_date": alert.end_date,
        "cabins": ",".join(_cabins_at_or_above(alert.cabin)),
        "include_trips": "true",
        "min_cabin_pct": max(0, min(100, alert.min_premium_pct)),
        "take": 500,
    }
    if alert.airline_list():
        params["carriers"] = ",".join(alert.airline_list())
    if alert.program_list():
        params["sources"] = ",".join(alert.program_list())
    if alert.max_stops == 0:
        params["only_direct_flights"] = "true"

    own = client is None
    client = client or httpx.Client(timeout=60)
    out, seen, skip = [], set(), 0
    try:
        for _ in range(10):  # hard cap on pages to protect the 1,000/day quota
            r = client.get(f"{BASE}/search", params={**params, "skip": skip},
                           headers={"Partner-Authorization": config.SEATS_AERO_API_KEY,
                                    "accept": "application/json"})
            r.raise_for_status()
            body = r.json()
            data = body.get("data", [])
            for row in data:
                if row.get("ID") not in seen:
                    seen.add(row.get("ID"))
                    out.append(row)
            if not body.get("hasMore") or not data:
                break
            skip += len(data)
            if body.get("cursor") is not None:
                params["cursor"] = body["cursor"]
    finally:
        if own:
            client.close()
    return out


def to_deals(rows: list[dict], alert: Alert) -> list[Deal]:
    deals: list[Deal] = []
    for row in rows:
        route = row.get("Route", {})
        program = route.get("Source") or row.get("Source", "")
        for t in row.get("AvailabilityTrips") or []:
            cabin = (t.get("Cabin") or "").lower()
            below_pct = float(t.get("MixedCabinPct") or 0)   # % of distance BELOW the trip's cabin
            segs = []
            for s in sorted(t.get("AvailabilitySegments") or [], key=lambda s: s.get("Order", 0)):
                segs.append(Segment(
                    flight_number=s.get("FlightNumber", ""),
                    origin=s.get("OriginAirport", ""),
                    destination=s.get("DestinationAirport", ""),
                    departs_at=s.get("DepartsAt", ""),
                    arrives_at=s.get("ArrivesAt", ""),
                    distance=int(s.get("Distance") or 0),
                    cabin=(s.get("Cabin") or cabin).lower(),
                    aircraft=s.get("AircraftCode", ""),
                ))
            o = segs[0].origin if segs else t.get("OriginAirport", route.get("OriginAirport", ""))
            d = segs[-1].destination if segs else t.get("DestinationAirport", route.get("DestinationAirport", ""))
            date = (t.get("DepartsAt") or row.get("Date", ""))[:10]
            taxes = t.get("TotalTaxes")
            deals.append(Deal(
                kind="award",
                key=f"award:{t.get('ID')}",
                title=f"{o} → {d} · {program} · {cabin.title()}",
                date=date,
                price_points=int(t.get("MileageCost") or 0),
                price_cash=(float(taxes) / config.SEATS_AERO_TAX_DIVISOR) if taxes is not None else None,
                currency=t.get("TaxesCurrency") or "USD",
                program=program,
                cabin=cabin,
                stops=int(t.get("Stops") or max(0, len(segs) - 1)),
                carriers=[c.strip() for c in (t.get("Carriers") or "").split(",") if c.strip()],
                premium_pct=round(100 - below_pct, 1),
                seats_left=t.get("RemainingSeats"),
                segments=segs,
                booking_url=award_link(program, o, d, date, alert.travelers),
                extra={"flight_numbers": t.get("FlightNumbers", ""), "duration_min": t.get("TotalDuration")},
            ))
    return deals


def find_deals(alert: Alert) -> list[Deal]:
    if not config.SEATS_AERO_API_KEY:
        from .mock import mock_award_deals
        return mock_award_deals(alert)
    return to_deals(search(alert), alert)
