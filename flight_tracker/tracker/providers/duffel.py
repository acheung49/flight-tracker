"""Live airline cash fares from Duffel. SEARCH ONLY: this module only creates offer requests
(price searches). It never creates orders, holds or payments, so it can't buy anything.
Docs: https://duffel.com/docs/api/v2/offer-requests/create-offer-request

Test tokens (duffel_test_...) only return Duffel's fake airline, so those results are marked
as sample data and kept out of price history."""
from __future__ import annotations
import httpx
from .. import config
from ..booking import google_flights_link
from ..models import Alert, Deal, Segment

URL = "https://api.duffel.com/air/offer_requests"
# Airports that share an IATA city code, so one search covers them all
CITY = {"HND": "TYO", "NRT": "TYO", "KIX": "OSA", "ITM": "OSA", "PVG": "SHA", "SHA": "SHA", "LHR": "LON", "LGW": "LON",
        "CDG": "PAR", "ORY": "PAR", "JFK": "NYC", "EWR": "NYC", "LGA": "NYC", "ICN": "SEL", "GMP": "SEL",
        "ORD": "CHI", "MDW": "CHI", "IAD": "WAS", "DCA": "WAS", "BWI": "WAS", "TPE": "TPE", "TSA": "TPE"}


def place(codes: str) -> str:
    """One code for Duffel: a shared city code if every airport is in it, else the first airport."""
    parts = [c.strip().upper() for c in codes.split(",") if c.strip()]
    cities = {CITY.get(c) for c in parts}
    return cities.pop() if len(cities) == 1 and None not in cities else parts[0]


def is_test() -> bool:
    return config.DUFFEL_ACCESS_TOKEN.startswith("duffel_test_")


def parse(body: dict, alert: Alert, day: str) -> list[Deal]:
    deals, test = [], is_test()
    for o in (body.get("data") or {}).get("offers") or []:
        if o.get("total_currency") and o["total_currency"] != config.CURRENCY:
            continue  # keep prices comparable
        sl = (o.get("slices") or [{}])[0]
        segs = []
        for s in sl.get("segments") or []:
            mc = (s.get("marketing_carrier") or {}).get("iata_code", "")
            segs.append(Segment(f"{mc} {s.get('marketing_carrier_flight_number', '')}".strip(),
                                (s.get("origin") or {}).get("iata_code", ""), (s.get("destination") or {}).get("iata_code", ""),
                                (s.get("departing_at") or "").replace("T", " ")[:16], (s.get("arriving_at") or "").replace("T", " ")[:16],
                                cabin=alert.cabin, aircraft=(s.get("aircraft") or {}).get("name", "")))
        if not segs:
            continue
        carriers = sorted({s.flight_number.split(" ")[0] for s in segs if s.flight_number})
        deals.append(Deal(kind="cash", key=f"cash:{day}:{'-'.join(s.flight_number for s in segs)}",
                          title=f"{segs[0].origin} → {segs[-1].destination} · {', '.join(carriers)} · {alert.cabin.title()}",
                          date=day, price_cash=float(o["total_amount"]), currency=o.get("total_currency", config.CURRENCY),
                          cabin=alert.cabin, stops=len(segs) - 1, carriers=carriers, premium_pct=100.0, segments=segs,
                          booking_url=google_flights_link(segs[0].origin, segs[-1].destination, day, alert.cabin),
                          extra={"source": "duffel", **({"sample": True, "duffel_test": True} if test else {})}))
    return deals


def find_cash_deals(alert: Alert, days: list[str]) -> list[Deal]:
    deals = []
    cabin = {"premium": "premium_economy"}.get(alert.cabin, alert.cabin)
    with httpx.Client(timeout=40) as c:
        for day in days:
            data = {"slices": [{"origin": place(alert.origin), "destination": place(alert.destination), "departure_date": day}],
                    "passengers": [{"type": "adult"} for _ in range(alert.travelers)], "cabin_class": cabin}
            if alert.max_stops is not None:
                data["max_connections"] = alert.max_stops
            r = c.post(URL, params={"return_offers": "true", "supplier_timeout": "15000"}, json={"data": data},
                       headers={"Authorization": f"Bearer {config.DUFFEL_ACCESS_TOKEN}", "Duffel-Version": "v2",
                                "Accept": "application/json"})
            r.raise_for_status()
            deals += parse(r.json(), alert, day)
    return deals
