from tracker import filters
from tracker.models import Alert, Deal, Segment
from tracker.providers import seats_aero


def alert(**kw):
    base = dict(origin="PVG", destination="SFO", start_date="2027-06-17", end_date="2027-06-19")
    base.update(kw)
    return Alert(**base)


def deal(**kw):
    base = dict(kind="award", key="k", title="t", date="2027-06-18", price_points=90000, price_cash=60.0,
                program="aeroplan", cabin="business", stops=0, carriers=["UA"], premium_pct=100.0)
    base.update(kw)
    return Deal(**base)


def test_matches_screenshot_alert():
    assert filters.why_rejected(alert(), deal()) is None


def test_each_filter():
    a = alert(airlines="UA,NH")
    assert filters.why_rejected(a, deal(stops=2)) == "too many stops"
    assert filters.why_rejected(a, deal(premium_pct=60)) == "premium % too low"
    assert filters.why_rejected(a, deal(price_cash=250)) == "fees too high"
    assert filters.why_rejected(a, deal(price_points=170000)) == "too many points"
    assert filters.why_rejected(a, deal(carriers=["UA", "CX"])) == "airline not allowed"
    assert filters.why_rejected(a, deal(date="2027-06-25")) == "outside dates"
    assert filters.why_rejected(a, deal(cabin="economy")) == "cabin too low"


def test_premium_pct_from_segments():
    d = deal(premium_pct=None, stops=1, segments=[
        Segment("MU1", "PVG", "NRT", "", "", distance=1100, cabin="economy"),
        Segment("NH8", "NRT", "SFO", "", "", distance=5100, cabin="business")])
    assert filters.premium_pct_from_segments(d, "business") == 82.3
    assert filters.why_rejected(alert(), d) is None
    assert filters.why_rejected(alert(min_premium_pct=90), d) == "premium % too low"


def test_cash_fare_ceiling():
    a = alert(kind="cash", cabin="economy", max_fees=700)
    assert filters.why_rejected(a, deal(kind="cash", price_points=None, price_cash=650, cabin="economy")) is None
    assert filters.why_rejected(a, deal(kind="cash", price_points=None, price_cash=750, cabin="economy")) == "fare too high"


def test_seats_aero_parsing():
    rows = [{"ID": "a1", "Date": "2027-06-18", "Route": {"Source": "aeroplan"}, "AvailabilityTrips": [{
        "ID": "t1", "Cabin": "business", "MileageCost": 87500, "TotalTaxes": 5610, "TaxesCurrency": "USD",
        "Stops": 1, "Carriers": "NH", "RemainingSeats": 2, "MixedCabinPct": 18, "DepartsAt": "2027-06-18T09:00:00Z",
        "AvailabilitySegments": [
            {"FlightNumber": "NH920", "OriginAirport": "PVG", "DestinationAirport": "NRT", "Distance": 1100, "Order": 0},
            {"FlightNumber": "NH8", "OriginAirport": "NRT", "DestinationAirport": "SFO", "Distance": 5100, "Order": 1}]}]}]
    [d] = seats_aero.to_deals(rows, alert())
    assert d.price_points == 87500 and d.price_cash == 56.10 and d.premium_pct == 82.0
    assert d.title.startswith("PVG → SFO") and "aircanada.com" in d.booking_url
    assert filters.why_rejected(alert(), d) is None
