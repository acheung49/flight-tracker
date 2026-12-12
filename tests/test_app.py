import os, tempfile
os.environ["TRACKER_DB"] = tempfile.mktemp(suffix=".db")
os.environ["CHECK_INTERVAL_MINUTES"] = "0"
os.environ["SEATS_AERO_API_KEY"] = ""
os.environ["SERPAPI_API_KEY"] = ""
from fastapi.testclient import TestClient
from tracker import config
config.SEATS_AERO_API_KEY = config.SERPAPI_API_KEY = ""
from tracker.app import app


def test_end_to_end_sample_mode():
    c = TestClient(app)
    r = c.post("/alerts", data={"origin": "PVG", "destination": "SFO", "start_date": "2027-06-17",
                                "end_date": "2027-06-19", "max_stops": "1", "min_premium_pct": "75",
                                "max_fees": "200", "max_points": "160000", "hotel_max_nightly": "300"},
               follow_redirects=True)
    assert r.status_code == 200 and "Flights (" in r.text and "Hotels in SFO" in r.text
    assert "flyingblue" not in r.text.split("Hotels at")[0]  # 145k pts but $310 fees: filtered out
    home = c.get("/")
    assert "Premium (75%)" in home.text
    deal_link = r.text.split('href="/deals/')[1].split('"')[0]
    assert "Approve" in c.get(f"/deals/{deal_link}").text
    # approval without the confirm box does not proceed
    assert "need_confirm" in c.post(f"/deals/{deal_link}/approve", follow_redirects=False).headers["location"]
    ok = c.post(f"/deals/{deal_link}/approve", data={"confirm": "true"})
    assert "Approval saved" in ok.text
    assert "approved" in c.get("/approvals").text


def test_seed_trip_and_hotel_dates():
    from tracker import seed, db, runner
    seed.main(); seed.main()  # idempotent
    trip = [a for a, _ in db.list_alerts() if a.name.startswith("Wedding trip")]
    assert len(trip) == 4
    shanghai = next(a for a in trip if "Shanghai (" in a.name)
    results = [runner.check(a) for a in trip]
    assert all(not r["errors"] for r in results), results
    page = TestClient(app).get(f"/alerts/{shanghai.id}").text
    assert "Hotels in Shanghai" in page and "2027-06-04 to 2027-06-10" in page
