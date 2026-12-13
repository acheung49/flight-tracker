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


TP_DATES = {"success": True, "data": [
    {"origin": "SFO", "destination": "TYO", "origin_airport": "SFO", "destination_airport": "HND", "price": 640,
     "airline": "ZG", "flight_number": "25", "departure_at": "2027-02-11T13:00:00-08:00", "transfers": 0, "duration": 650},
    {"origin": "SFO", "destination": "TYO", "origin_airport": "SFO", "destination_airport": "NRT", "price": 520,
     "airline": "CI", "flight_number": "3", "departure_at": "2027-02-20T01:00:00-08:00", "transfers": 1}]}
TP_MONTHS = {"success": True, "data": {"2027-01": {"price": 590, "departure_at": "2027-01-14T10:00:00-08:00"},
                                       "2027-03": {"price": 610, "departure_at": "2027-03-03T10:00:00-08:00"}}}


def test_travelpayouts_cached_deals_and_months(monkeypatch):
    from tracker.providers import travelpayouts
    monkeypatch.setattr(config, "TRAVELPAYOUTS_TOKEN", "t")
    seen = []
    monkeypatch.setattr(travelpayouts, "_get", lambda path, params: seen.append((path, params)) or
                        (TP_DATES if path == "prices_for_dates" else TP_MONTHS))
    deals = travelpayouts.find_cash_deals(ALERT)
    assert [d.price_cash for d in deals] == [640] and deals[0].extra["cached"]   # 02-20 is outside the alert's dates
    assert seen[0][1]["origin"] == "SFO" and seen[0][1]["destination"] == "TYO" and seen[0][1]["departure_at"] == "2027-02"
    assert travelpayouts.cheapest_by_month(ALERT) == [("2027-01-14", 590.0), ("2027-03-03", 610.0)]
    biz = Alert(**{**ALERT.as_dict(), "cabin": "business"})
    assert not travelpayouts.supports(biz)


def test_cached_prices_never_email_and_watch_saves_paid_searches(monkeypatch):
    from datetime import date
    from tracker import db, notify, predict, runner
    from tracker.providers import travelpayouts
    monkeypatch.setattr(config, "TRAVELPAYOUTS_TOKEN", "t"); monkeypatch.setattr(config, "SERPAPI_API_KEY", "s")
    monkeypatch.setattr(config, "SERPAPI_MONTHLY", 10_000)
    paid = []
    monkeypatch.setattr(serpapi, "find_cash_deals", lambda a, ins=None, days=None: paid.append(days) or [])
    monkeypatch.setattr(travelpayouts, "_get", lambda path, params: TP_DATES if path == "prices_for_dates" else TP_MONTHS)
    sent = []
    monkeypatch.setattr(notify, "send", lambda alert, new, **k: sent.append(new) or ["email"])
    a = Alert(**{**ALERT.as_dict(), "id": None})
    a.id = db.save_alert(a)
    runner.check(a, force=True)
    assert not sent and any(d.extra.get("cached") for _, d, _ in db.deals_for(a.id))
    # history watch: free cached prices daily, a paid Google search only every 4 weeks
    w = Alert(**{**ALERT.as_dict(), "id": None, "history_watch": True, "name": "tp watch"})
    w.id = db.save_alert(w)
    r1 = runner.check(w)
    with db.conn() as c:
        c.execute("UPDATE alerts SET last_serpapi=datetime('now','-2 days') WHERE id=?", (w.id,))
    r2 = runner.check(w)
    assert r1["paid"] is True and r2["paid"] is False and len(paid) == 2  # 1 from the alert above, 1 from the watch
    with db.conn() as c:
        rows = c.execute("SELECT travel_date FROM route_prices WHERE route=? AND observed_on=?",
                         (predict.route_key(w), date.today().isoformat())).fetchall()
    assert {"2027-01-14", "2027-03-03"} <= {r["travel_date"] for r in rows}
