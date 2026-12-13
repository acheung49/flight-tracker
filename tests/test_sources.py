import test_app  # noqa: F401  (temp database and config)
from tracker import budget, config
from tracker.models import Alert
from tracker.providers import cash, duffel, searchapi, serpapi

ALERT = Alert(origin="SFO,SJC,OAK", destination="HND,NRT", start_date="2027-02-10", end_date="2027-02-12",
              kind="cash", cabin="economy", max_fees=2000, max_points=None)
SEARCHAPI_BODY = {
    "best_flights": [{"flights": [{"departure_airport": {"id": "SFO", "date": "2027-02-10", "time": "11:00"},
                                   "arrival_airport": {"id": "HND", "date": "2027-02-11", "time": "15:30"},
                                   "airplane": "Boeing 787", "flight_number": "UA 837"}], "price": 812, "total_duration": 690}],
    "price_insights": {"lowest_price": 812, "price_level": "high", "typical_price_range": {"low_price": 600, "high_price": 760},
                       "price_history": [{"price": 700, "iso_date": "2026-12-01T05:00:00Z"}]}}
DUFFEL_BODY = {"data": {"offers": [{"total_amount": "799.40", "total_currency": "USD", "slices": [{"segments": [
    {"marketing_carrier": {"iata_code": "UA"}, "marketing_carrier_flight_number": "837", "origin": {"iata_code": "SFO"},
     "destination": {"iata_code": "HND"}, "departing_at": "2027-02-10T11:00:00", "arriving_at": "2027-02-11T15:30:00",
     "aircraft": {"name": "Boeing 787"}}]}]}]}}


def test_searchapi_parse_and_insights_shape():
    deals = searchapi.parse(SEARCHAPI_BODY, ALERT, "2027-02-10")
    assert deals[0].price_cash == 812 and deals[0].key == "cash:2027-02-10:UA 837"
    ins = searchapi.normalize_insights(SEARCHAPI_BODY["price_insights"])
    assert ins["typical_price_range"] == [600, 760] and ins["price_history"][0][1] == 700


def test_duffel_parse_city_codes_and_test_mode(monkeypatch):
    assert duffel.place("HND,NRT") == "TYO" and duffel.place("SFO,SJC,OAK") == "SFO" and duffel.place("DAD") == "DAD"
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "duffel_live_x")
    d = duffel.parse(DUFFEL_BODY, ALERT, "2027-02-10")[0]
    assert d.price_cash == 799.40 and d.key == "cash:2027-02-10:UA 837" and not d.extra.get("sample")
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "duffel_test_x")
    assert duffel.parse(DUFFEL_BODY, ALERT, "2027-02-10")[0].extra["duffel_test"]


def test_duffel_only_searches(monkeypatch):
    """The tracker only ever POSTs offer requests to Duffel, never orders or payments."""
    import inspect
    src = inspect.getsource(duffel)
    urls = [l for l in src.splitlines() if "api.duffel.com" in l]
    assert urls == ['URL = "https://api.duffel.com/air/offer_requests"'] and "c.post(URL" in src and src.count(".post(") == 1


def test_rotation_budgets_and_dedupe(monkeypatch):
    calls = []
    monkeypatch.setattr(config, "SERPAPI_API_KEY", "s"); monkeypatch.setattr(config, "SEARCHAPI_API_KEY", "a")
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "duffel_live_x")
    monkeypatch.setattr(config, "SERPAPI_MONTHLY", 2); monkeypatch.setattr(config, "SEARCHAPI_MONTHLY", 100)
    monkeypatch.setattr(config, "DUFFEL_MONTHLY", 300)
    monkeypatch.setattr(serpapi, "find_cash_deals", lambda a, ins=None, days=None: calls.append(("serpapi", days)) or [])
    monkeypatch.setattr(searchapi, "find_cash_deals", lambda a, ins=None, days=None: calls.append(("searchapi", days)) or
                        searchapi.parse(SEARCHAPI_BODY, a, days[0]))
    monkeypatch.setattr(duffel, "find_cash_deals", lambda a, days: calls.append(("duffel", days)) or
                        duffel.parse(DUFFEL_BODY, a, days[0]))
    before = {p: budget.used(p) for p in ("serpapi", "searchapi", "duffel")}
    found = cash.find_cash_deals(ALERT, [])
    # SerpApi had 2 searches left: first 2 dates there, the 3rd date falls over to SearchApi; Duffel adds 3 dates
    assert calls[0] == ("serpapi", ["2027-02-10", "2027-02-11"]) and calls[1] == ("searchapi", ["2027-02-12"])
    assert calls[2][0] == "duffel" and len(calls[2][1]) == 3
    assert budget.used("serpapi") - before["serpapi"] == 2 and budget.used("duffel") - before["duffel"] == 3
    # same flight from two sources: one entry, cheaper price
    assert len([d for d in found if d.key.endswith("UA 837")]) == 2  # different dates (02-10 duffel, 02-12 searchapi)
    calls.clear()
    found = cash.find_cash_deals(ALERT, [])  # SerpApi now spent: SearchApi takes all 3 dates
    assert calls[0] == ("searchapi", ["2027-02-10", "2027-02-11", "2027-02-12"])
    same_day = [d for d in found if d.key == "cash:2027-02-10:UA 837"]
    assert len(same_day) == 1 and same_day[0].price_cash == 799.40
    assert not cash.hotels_allowed()
