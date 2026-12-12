"""Apply an alert's filters to deals. Providers pre-filter where their APIs allow,
but everything is re-checked here so results are consistent across sources."""
from __future__ import annotations
from .models import Alert, Deal, CABIN_RANK


def premium_pct_from_segments(deal: Deal, min_cabin: str) -> float | None:
    """% of flown distance in `min_cabin` or higher, from segment data."""
    total = sum(s.distance for s in deal.segments)
    if not total:
        return None
    good = sum(s.distance for s in deal.segments
               if CABIN_RANK.get(s.cabin, 0) >= CABIN_RANK.get(min_cabin, 0))
    return round(100 * good / total, 1)


def why_rejected(alert: Alert, deal: Deal) -> str | None:
    """Return a reason the deal fails the alert, or None if it matches."""
    if deal.kind == "hotel":
        if alert.hotel_max_nightly is not None and (deal.price_cash or 0) > alert.hotel_max_nightly:
            return "hotel over budget"
        rating = deal.extra.get("rating")
        if alert.hotel_min_rating and rating is not None and rating < alert.hotel_min_rating:
            return "hotel rating too low"
        return None

    if not (alert.start_date <= deal.date <= alert.end_date):
        return "outside dates"
    if alert.max_stops is not None and deal.stops > alert.max_stops:
        return "too many stops"
    wanted = alert.airline_list()
    if wanted and not set(deal.carriers) <= set(wanted):
        return "airline not allowed"

    if deal.kind == "award":
        if alert.program_list() and deal.program.lower() not in alert.program_list():
            return "program not selected"
        if CABIN_RANK.get(deal.cabin, 0) < CABIN_RANK.get(alert.cabin, 0):
            return "cabin too low"
        pct = deal.premium_pct
        if pct is None:
            pct = premium_pct_from_segments(deal, alert.cabin)
        if pct is not None and pct < alert.min_premium_pct:
            return "premium % too low"
        if alert.max_points is not None and (deal.price_points or 0) > alert.max_points:
            return "too many points"
        if alert.max_fees is not None and deal.price_cash is not None and deal.price_cash > alert.max_fees:
            return "fees too high"
    else:  # cash fare: max_fees is the fare ceiling
        if alert.max_fees is not None and (deal.price_cash or 0) > alert.max_fees:
            return "fare too high"
    return None


def apply(alert: Alert, deals: list[Deal]) -> list[Deal]:
    hits = [d for d in deals if why_rejected(alert, d) is None]
    key = (lambda d: (d.price_points or 0, d.price_cash or 0)) if alert.kind == "award" else (lambda d: d.price_cash or 0)
    return sorted(hits, key=key)
