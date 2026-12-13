"""Cash fares from every configured source, within each source's monthly budget.

Google Flights data (with price history) comes from SerpApi first, then SearchApi when SerpApi is
running low. Duffel adds live airline prices for a few dates on top. Hotels stay on SerpApi.
With no keys at all, sample data is used."""
from __future__ import annotations
from .. import budget, config
from ..models import Alert, Deal
from . import duffel, searchapi, serpapi, travelpayouts
from .serpapi import _days

DUFFEL_DATES = 3  # Duffel checks at most this many dates per alert check


def any_key() -> bool:
    return bool(config.SERPAPI_API_KEY or config.SEARCHAPI_API_KEY or config.DUFFEL_ACCESS_TOKEN
                or config.TRAVELPAYOUTS_TOKEN)


def find_cash_deals(alert: Alert, insights: list | None = None, errors: list | None = None,
                    paid: bool = True) -> list[Deal]:
    """paid=False: only the free cached source (Travelpayouts)."""
    if not any_key():
        return serpapi.find_cash_deals(alert, insights)  # sample data
    errors = errors if errors is not None else []
    found: list[Deal] = []
    if travelpayouts.supports(alert):
        try:
            found += travelpayouts.find_cash_deals(alert)
        except Exception as e:
            errors.append(f"travelpayouts: {e}")
    if not paid:
        return found
    days = _days(alert)
    google_done = False
    for name, key, fn in (("serpapi", config.SERPAPI_API_KEY, lambda d: serpapi.find_cash_deals(alert, insights, days=d)),
                          ("searchapi", config.SEARCHAPI_API_KEY, lambda d: searchapi.find_cash_deals(alert, insights, days=d))):
        if google_done or not key:
            continue
        left = budget.remaining(name)
        if left <= 0:
            continue
        use = days[:left]
        try:
            budget.spend(name, len(use))
            found += fn(use)
            google_done = len(use) == len(days)
            days = days[len(use):] or days  # a nearly-empty budget covers the first dates, the next source the rest
        except Exception as e:
            errors.append(f"{name}: {e}")
    if config.DUFFEL_ACCESS_TOKEN:
        dd = _days(alert)[:min(DUFFEL_DATES, budget.remaining("duffel"))]
        if dd:
            try:
                budget.spend("duffel", len(dd))
                found += duffel.find_cash_deals(alert, dd)
            except Exception as e:
                errors.append(f"duffel: {e}")
    return dedupe(found)


def live_only(deals: list[Deal]) -> list[Deal]:
    return [d for d in deals if not d.extra.get("cached")]


def dedupe(deals: list[Deal]) -> list[Deal]:
    """Same flights from two sources: keep the cheaper price."""
    best: dict[str, Deal] = {}
    for d in deals:
        if d.key not in best or (d.price_cash or 0) < (best[d.key].price_cash or 0):
            best[d.key] = d
    return list(best.values())


def hotels_allowed() -> bool:
    return not config.SERPAPI_API_KEY or budget.remaining("serpapi") > 0
