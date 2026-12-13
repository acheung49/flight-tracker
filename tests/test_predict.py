from datetime import date, timedelta
import test_app  # noqa: F401  (sets up the temp database and config)
from tracker import config, db, news, predict
from tracker.models import Alert

TODAY = date(2026, 12, 13)
RSS = """<rss><channel>
<item><title>Vietnam Airlines launches new nonstop service to Da Nang</title><link>https://ex.com/1</link><pubDate>Wed, 09 Dec 2026 10:00:00 GMT</pubDate><source>Ex</source></item>
<item><title>Big fare sale on flights to Da Nang this week</title><link>https://ex.com/2</link><pubDate>Thu, 10 Dec 2026 10:00:00 GMT</pubDate><source>Ex</source></item>
<item><title>Airline pilots strike threatens flights</title><link>https://ex.com/3</link><pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate><source>Ex</source></item>
</channel></rss>"""


def cash_alert(start="2027-06-09"):
    a = Alert(origin="PVG", destination="DAD", start_date=start, end_date=start, kind="cash", cabin="economy",
              max_fees=350)
    a.id = db.save_alert(a)
    return a


def test_news_parse_and_signal():
    items = news.parse(RSS)
    assert [i["signal"] for i in items] == [-1, -1, 1] and items[0]["published"] == "2026-12-09"


def test_google_says_high_makes_a_labelled_guess():
    a = cash_alert()
    ins = {"typical_price_range": [300, 380], "price_level": "high", "price_history": []}
    g = predict.analyze(a, 520, [], ins, [], TODAY)
    assert g and g["target"] == 380 and g["unit"] == "usd" and g["headline"].startswith("Could drop to about $380")
    assert any("higher than usual" in r for r in g["reasons"])
    assert g["window_end"] <= (date(2027, 6, 9) - timedelta(days=21)).isoformat()


def test_no_guess_without_evidence_or_too_close():
    a = cash_alert()
    assert predict.analyze(a, 300, [], {"typical_price_range": [300, 380], "price_level": "typical"}, [], TODAY) is None
    # news alone never makes a prediction
    assert predict.analyze(a, 520, [], None, news.parse(RSS)[:2], TODAY) is None
    near = cash_alert((TODAY + timedelta(days=20)).isoformat())
    assert predict.analyze(near, 900, [], {"typical_price_range": [300, 380]}, [], TODAY) is None


def test_news_adds_confidence():
    a = cash_alert()
    ins = {"typical_price_range": [300, 380], "price_level": "high"}
    g = predict.analyze(a, 520, [], ins, news.parse(RSS)[:2], TODAY)
    assert g["confidence"] == "medium" and len(g["news"]) == 2


def test_lifecycle_hit_missed_and_retire(monkeypatch):
    monkeypatch.setattr(news, "headlines", lambda q: [])
    a = cash_alert()
    predict.record(a, None, [("2027-06-09", {"typical_price_range": [300, 380], "price_level": "high"})])
    g = predict.update(a, 520, today=TODAY)
    assert g and predict.update(a, 500, today=TODAY) is None  # one open prediction at a time
    predict.update(a, 370, today=TODAY + timedelta(days=3))
    p = predict.visible([a.id])[0]
    assert p["status"] == "hit" and p["best_seen"] == 370

    b = cash_alert()
    predict.record(b, None, [("2027-06-09", {"typical_price_range": [300, 380], "price_level": "high"})])
    g = predict.update(b, 520, today=TODAY)
    predict.update(b, 510, today=date.fromisoformat(g["window_end"]) + timedelta(days=1))
    p = predict.visible([b.id])[0]
    assert p["status"] == "missed" and p["best_seen"] == 510 and p["retires_on"]
    # finished predictions stay up for PREDICTION_KEEP_DAYS, then retire
    with db.conn() as c:
        c.execute("UPDATE predictions SET resolved_at='2020-01-01 00:00:00' WHERE alert_id=?", (b.id,))
    assert predict.visible([b.id]) == []


def test_prediction_shows_on_pages_with_banner(monkeypatch):
    monkeypatch.setattr(news, "headlines", lambda q: [])
    c = test_app.client_for("owner@example.com")
    c.post("/alerts", data={**test_app.ALERT, "kind": "cash", "cash_budget": "50", "name": "Outlook test",
                            "start_date": "2027-06-09", "end_date": "2027-06-09"})
    a = [a for a, _ in db.list_alerts() if a.name == "Outlook test"][0]
    page = c.get(f"/alerts/{a.id}").text  # sample data reads as "high" so a guess is made
    assert "Prediction" in page and "not a promise" in page
    assert "Price outlook" in c.get("/").text
    with db.conn() as cx:
        cx.execute("UPDATE predictions SET status='missed', resolved_at=? WHERE alert_id=?", (db.now(), a.id))
    assert "didn&#39;t pan out" in c.get(f"/alerts/{a.id}").text or "didn't pan out" in c.get(f"/alerts/{a.id}").text


def test_fuel_parse_and_trend():
    from tracker import market
    days = [date(2026, 6, 1) + timedelta(days=i) for i in range(190)]
    csv = "observation_date,DJFUELUSGULF\n" + "\n".join(
        f"{d},{'' if i == 5 else round(4.4 - 1.5 * i / 190, 3)}" for i, d in enumerate(days))
    series = market.parse_fred(csv)
    assert len(series) == 189 and series[0] == ("2026-06-01", 4.4)
    t = market.trend(series)
    assert t["latest"] < 3.0 and t["change_pct"] < -10


def test_dot_quarter_average():
    from tracker import market
    rows = [{"year": y, "quarter": q, "fare": f, "passengers": 100} for y, q, f in
            [(2025, 2, 250), (2024, 2, 230), (2023, 2, 210), (2022, 2, 100), (2025, 3, 300)]]
    qa = market.quarter_average(rows, 2)
    assert qa["fare"] == 230 and qa["years"] == "2023 to 2025" and qa["quarter_name"] == "April to June"
    assert market._us_city("SFO,OAK") == ["San Francisco", "Oakland"] and market._us_city("DAD") == []


def test_last_year_dip_and_fuel_and_dot_signals():
    a = cash_alert()
    lead = (date(2027, 6, 9) - TODAY).days
    past = [(lead + 3, 500), (lead - 20, 410), (lead - 40, 430)]  # last year it fell from 500 to 410 soon after
    down = {"jet": {"latest": 2.95, "change_pct": -33.0, "as_of": "2026-12-08"}, "brent": {"latest": 61, "change_pct": -20.0}}
    g = predict.analyze(a, 520, [], None, [], TODAY, past=past, fuel=down)
    assert g and g["target"] == round(410 * 1.05)
    assert any("Last year this route dipped" in r for r in g["reasons"]) and any("Jet fuel is $2.95" in r for r in g["reasons"])
    # fuel alone (or rising last year) never makes a guess
    assert predict.analyze(a, 520, [], None, [], TODAY, fuel=down) is None
    rose = [(lead + 3, 400), (lead - 20, 480)]
    assert predict.analyze(a, 520, [], None, [], TODAY, past=rose, fuel=down) is None
    # US routes: past years' DOT average for the travel quarter
    us = Alert(origin="SFO", destination="ORD", start_date="2027-06-09", end_date="2027-06-09", kind="cash",
               cabin="economy", max_fees=400)
    dot = [{"year": y, "quarter": 2, "fare": 240, "passengers": 100} for y in (2023, 2024, 2025)]
    g = predict.analyze(us, 420, [], None, [], TODAY, dot=dot, fuel=down)
    assert g and g["target"] == 264 and any("US DOT" in r for r in g["reasons"])


def test_route_history_survives_alert_and_dedupes_per_day():
    a = cash_alert("2026-06-10")
    predict.record(a, 500, today=date(2026, 3, 1)); predict.record(a, 450, today=date(2026, 3, 1))
    predict.record(a, 400, today=date(2026, 4, 1))
    db.delete_alert(a.id)
    b = cash_alert("2027-06-09")
    rows = predict.last_year(b, date(2027, 3, 1))
    assert sorted(v for _, v in rows) == [400, 450]
