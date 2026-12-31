"""Trip planner: who sees a trip, two people saving at once, and what may be stored."""
import copy, shutil, subprocess
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from tracker import db, trips
from tracker.app import app
from test_app import client_for

ROOT = Path(__file__).resolve().parent.parent
PLAN = {"name": "Test trip", "start": "2027-02-01", "days": 3, "dayStart": "09:00", "starts": {"2": "10:30"}, "base": {"2": "b"}, "far": "transit",
        "walkMax": 1.5, "legs": {"a>b": {"mode": "walk", "min": 12}}, "events": [{"date": "2027-02-01", "time": "08:15", "text": "Train"}],
        "places": [{"id": "a", "type": "Museum", "name": "First", "addr": "", "lat": 35.0, "lng": 135.5, "day": 1, "hours": "09:00-17:00",
                    "ideal": "morning", "dur": 60, "notes": "", "must": True},
                   {"id": "b", "type": "", "name": "Hotel", "addr": "", "lat": None, "lng": None, "day": 0, "hours": "", "ideal": "any",
                    "dur": 0, "notes": "", "stay": {"in": "2027-02-01", "out": "2027-02-03"}}]}


def person(email):
    db.add_invite(email, None)
    return client_for(email)


@pytest.fixture
def family():
    """Two people in one group, and someone outside it."""
    ann, ben, eve = person("ann@example.com"), person("ben@example.com"), person("eve@example.com")
    gid = db.create_group("Family", db.user_by_email("ann@example.com")["id"], "ann@example.com")
    db.add_group_member(gid, "ben@example.com", 1)
    return ann, ben, eve, gid


def make(c, group_id=None, **changes):
    r = c.post("/api/trips", json={"data": {**copy.deepcopy(PLAN), **changes}, "group_id": group_id})
    assert r.status_code == 201, r.text
    return r.json()


def ids(c):
    return {t["id"] for t in c.get("/api/trips").json()["trips"]}


def test_needs_sign_in():
    c = TestClient(app)
    assert c.get("/trips", follow_redirects=False).headers["location"] == "/login"
    for method, url in (("GET", "/api/trips"), ("GET", "/api/trips/versions"), ("POST", "/api/trips"), ("PUT", "/api/trips/1"),
                        ("DELETE", "/api/trips/1"), ("POST", "/api/trips/1/share"), ("GET", "/api/sheet?id=" + "x" * 30)):
        assert c.request(method, url, json={} if method in ("POST", "PUT") else None).status_code == 401, url


def test_round_trip_and_page(family):
    ann = family[0]
    t = make(ann)
    assert t["data"] == PLAN and t["version"] == 1 and t["mine"] and t["group_id"] is None and t["by"] is None
    page = ann.get("/trips")
    assert page.status_code == 200 and "planner.js" in page.text and "ann@example.com" not in page.text
    assert 'href="/trips"' in ann.get("/groups").text


def test_private_until_shared(family):
    ann, ben, eve, gid = family
    t = make(ann)
    url = f"/api/trips/{t['id']}"
    admin = client_for("owner@example.com")
    for other in (ben, eve, admin):  # the site owner can't read private trips either
        assert t["id"] not in ids(other) and t["id"] not in other.get("/api/trips/versions").json()
        assert other.put(url, json={"version": 1, "data": PLAN}).status_code == 404
        assert other.delete(url).status_code == 404
        assert other.post(url + "/share", json={"group_id": gid}).status_code == 404
    assert ann.post(url + "/share", json={"group_id": gid}).json()["group"] == "Family"
    assert t["id"] in ids(ben) and t["id"] not in ids(eve)
    assert "Test trip" in ben.get(f"/groups/{gid}").text


def test_members_edit_but_only_owner_or_organizer_manage(family):
    ann, ben, eve, gid = family
    t = make(ann, gid)
    url = f"/api/trips/{t['id']}"
    saved = ben.put(url, json={"version": 1, "data": {**PLAN, "name": "Renamed"}})
    assert saved.status_code == 200 and not saved.json()["can_manage"]
    seen = [x for x in ann.get("/api/trips").json()["trips"] if x["id"] == t["id"]][0]
    assert seen["data"]["name"] == "Renamed" and seen["by"] == "ben@example.com"
    assert ben.delete(url).status_code == 403 and ben.post(url + "/share", json={"group_id": None}).status_code == 403
    # Ann organizes the group, so she can take Ben's trip out of it, and then no longer sees it
    bens = make(ben, gid)
    assert ann.post(f"/api/trips/{bens['id']}/share", json={"group_id": None}).json() is None
    assert bens["id"] in ids(ben) and bens["id"] not in ids(ann)
    assert ann.delete(url).status_code == 200 and t["id"] not in ids(ben)


def test_second_save_does_not_overwrite_the_first(family):
    ann, ben, _, gid = family
    t = make(ann, gid)
    url = f"/api/trips/{t['id']}"
    assert ann.put(url, json={"version": 1, "data": {**PLAN, "name": "Ann's"}}).json()["version"] == 2
    r = ben.put(url, json={"version": 1, "data": {**PLAN, "name": "Ben's"}})
    assert r.status_code == 409 and r.json()["version"] == 2 and r.json()["data"]["name"] == "Ann's"


def test_leaving_or_deleting_the_group(family):
    ann, ben, _, gid = family
    t, bens = make(ann, gid), make(ben, gid)
    db.remove_group_member(gid, "ben@example.com")
    assert t["id"] not in ids(ben) and bens["id"] in ids(ben)
    assert ben.post("/api/trips", json={"data": PLAN, "group_id": gid}).status_code == 403
    ann.post(f"/groups/{gid}/delete")
    assert t["id"] in ids(ann) and bens["id"] not in ids(ann) and bens["id"] in ids(ben)


def test_only_known_fields_are_kept(family):
    ann = family[0]
    bad = '"><img src=x onerror=alert(1)>'
    t = make(ann, start="2027-02-01", days=10**400, dayStart=bad, far=bad, walkMax="x", extra=bad, starts={"1": bad, bad: "09:00"}, base={"1": bad, bad: "a", "2": ["a"]},
             legs={"a>b": {"mode": bad}, "a>" + bad: {"mode": "walk"}}, events=[{"date": bad, "text": "x"}, {"date": "2027-02-01", "time": bad}],
             places=[{"id": bad, "name": "no"}, "no", {"id": "a", "name": bad, "ideal": bad, "osm": bad, "check": bad, "lat": 999, "lng": 1,
                                                       "dur": None, "day": -4, "stay": {"in": bad, "out": "2027-02-02"}, "x": bad}])["data"]
    assert t["places"] == [{"id": "a", "type": "", "name": bad, "addr": "", "lat": None, "lng": None, "day": 0, "hours": "",
                            "ideal": "any", "dur": 60, "notes": ""}]  # names are free text; the page escapes them
    assert (t["days"], t["dayStart"], t["far"], t["walkMax"], t["starts"], t["base"], t["legs"]) == (3, "09:00", "transit", 1.5, {}, {}, {})
    assert t["events"] == [{"date": "2027-02-01", "time": "", "text": ""}] and "extra" not in t
    for junk in (None, [], {}, {"start": "soon", "places": []}, {"start": "2027-02-01", "places": "x"}):
        assert ann.post("/api/trips", json={"data": junk}).status_code == 422
    many = [{"id": f"p{i}"} for i in range(trips.MAX_PLACES + 1)]
    assert ann.post("/api/trips", json={"data": {**PLAN, "places": many}}).status_code == 422


def test_other_sites_are_refused(family):
    ann = family[0]
    assert ann.post("/api/trips", json={"data": PLAN}, headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert ann.post("/api/trips", content="{}", headers={"content-type": "text/plain"}).status_code in (415, 422)
    assert ann.get("/api/trips").headers["cache-control"] == "no-store"


def test_sheet_download(family, monkeypatch):
    ann, asked = family[0], []

    def google(request):
        asked.append(str(request.url))
        if "private" in str(request.url):
            return httpx.Response(200, headers={"content-type": "text/html"}, text="Sign in")
        if "huge" in str(request.url):
            return httpx.Response(200, headers={"content-type": trips.XLSX}, content=b"x" * (trips.MAX_SHEET + 1))
        return httpx.Response(200, headers={"content-type": trips.XLSX}, content=b"PK-file")
    client = httpx.Client(transport=httpx.MockTransport(google))
    monkeypatch.setattr(trips.httpx, "stream", client.stream)
    ok = ann.get("/api/sheet?id=" + "s" * 30)
    assert ok.content == b"PK-file" and ok.headers["cache-control"] == "no-store"
    assert ann.get("/api/sheet?pub=" + "p" * 30).status_code == 200
    assert asked == [f"https://docs.google.com/spreadsheets/d/{'s' * 30}/export?format=xlsx", f"https://docs.google.com/spreadsheets/d/e/{'p' * 30}/pub?output=xlsx"]
    assert ann.get("/api/sheet?id=private" + "x" * 20).status_code == 404
    assert ann.get("/api/sheet?id=huge" + "x" * 20).status_code == 413
    for bad in ("", "short", "https://example.com/aaaaaaaaaaaaaaa", "../" + "x" * 30):
        assert ann.get("/api/sheet", params={"id": bad}).status_code == 400
    assert len(asked) == 4


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_planning_logic():
    r = subprocess.run(["node", str(ROOT / "tests" / "planner_core.test.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
