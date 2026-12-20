import os, tempfile, re
os.environ["TRACKER_DB"] = tempfile.mktemp(suffix=".db")
os.environ["CHECK_INTERVAL_MINUTES"] = "0"
from fastapi.testclient import TestClient
from tracker import config
config.SEATS_AERO_API_KEY = config.SERPAPI_API_KEY = ""
config.SMTP_USER = config.SMTP_PASSWORD = ""
config.ADMIN_EMAILS = ["owner@example.com"]
config.PREDICTION_NEWS = config.PREDICTION_MARKET_DATA = False  # no network in tests
config.DB_PATH = os.environ["TRACKER_DB"]
from tracker import auth, db
from tracker.app import app

ALERT = {"origin": "San Francisco Bay Area (SFO, OAK, SJC)", "destination": "Da Nang", "start_date": "2027-06-17",
         "end_date": "2027-06-19", "kind": "award", "cabin": "business", "travelers": "1", "max_stops": "1",
         "min_premium_pct": "75", "max_fees": "200", "max_points": "160,000", "want_hotels": "true",
         "hotel_max_nightly": "300", "hotel_check_in": "2027-06-18", "hotel_check_out": "2027-06-22", "notify_email": "true"}


def client_for(email):
    """Sign in through the real emailed-link flow (link is shown on screen when SMTP is off)."""
    c = TestClient(app)
    r = c.post("/login", data={"email": email})
    m = re.search(r'href="[^"]*(/login/verify\?token=[^"]+)"', r.text)
    assert m, "no sign-in link: " + email
    assert c.get(m.group(1), follow_redirects=False).status_code == 303
    return c


def test_login_required_and_invite_only():
    c = TestClient(app)
    assert c.get("/", follow_redirects=False).headers["location"] == "/login"
    r = c.post("/login", data={"email": "stranger@example.com"})
    assert "login/verify" not in r.text and "has been invited" in r.text  # same message, no link
    owner = client_for("owner@example.com")
    assert "No alerts yet" in owner.get("/").text


def test_magic_link_single_use():
    c = TestClient(app)
    db.add_invite("once@example.com", None)
    link = re.search(r'(/login/verify\?token=[^"]+)"', c.post("/login", data={"email": "once@example.com"}).text).group(1)
    assert c.get(link, follow_redirects=False).status_code == 303
    assert TestClient(app).get(link).status_code == 400


def test_session_cookie_tamper():
    tok = auth.make_session(1)
    assert auth.read_session(tok) == 1
    assert auth.read_session(tok.replace("1.", "2.", 1)) is None


def test_guided_alert_end_to_end():
    c = client_for("owner@example.com")
    r = c.post("/alerts", data=ALERT, follow_redirects=True)
    assert r.status_code == 200 and "Flights</h2>" in r.text and "Hotels in Da Nang" in r.text
    a = [a for a, _ in db.list_alerts() if a.destination == "DAD"][0]
    assert a.origin == "SFO,OAK,SJC" and a.max_points == 160000 and a.hotel_check_in == "2027-06-18"
    home = c.get("/").text
    assert "160,000 pts" in home and "Da Nang" in home and "DAD" in home
    deal = r.text.split('href="/deals/')[1].split('"')[0]
    assert "need_confirm" in c.post(f"/deals/{deal}/approve", follow_redirects=False).headers["location"]
    assert "Approved" in c.post(f"/deals/{deal}/approve", data={"confirm": "true"}).text
    assert "Approved ·" in c.get("/approvals").text


def test_guided_form_errors_and_cash_defaults():
    c = client_for("owner@example.com")
    bad = c.post("/alerts", data={**ALERT, "origin": "Atlantis"})
    assert bad.status_code == 400 and "find the airport" in bad.text
    nobudget = c.post("/alerts", data={**ALERT, "kind": "cash", "cabin": "economy"})
    assert nobudget.status_code == 400 and "only alert you about good fares" in nobudget.text
    ok = c.post("/alerts", data={"origin": "Shanghai", "destination": "DAD", "start_date": "2027-06-09",
                                 "kind": "cash", "cabin": "economy", "cash_budget": "350"}, follow_redirects=False)
    a = db.get_alert(int(ok.headers["location"].rsplit("/", 1)[1]))
    assert (a.origin, a.end_date, a.max_fees, a.max_points, a.hotel_max_nightly) == ("PVG,SHA", "2027-06-09", 350.0, None, None)


def test_people_cannot_see_each_other():
    owner = client_for("owner@example.com")
    owner.post("/people/invite", data={"emails": "mom@example.com, friend@example.com"})
    assert "mom@example.com" in owner.get("/people").text
    mom = client_for("mom@example.com")
    assert mom.get("/people").status_code == 404
    r = mom.post("/alerts", data=ALERT, follow_redirects=False)
    mom_alert = r.headers["location"]
    friend = client_for("friend@example.com")
    assert friend.get(mom_alert).status_code == 404
    assert friend.post(mom_alert + "/delete").status_code == 404
    assert "No alerts yet" in friend.get("/").text
    owner.post("/people/uninvite", data={"email": "friend@example.com"})
    assert "login/verify" not in TestClient(app).post("/login", data={"email": "friend@example.com"}).text


def test_pwa_files():
    c = TestClient(app)
    assert c.get("/manifest.webmanifest").json()["display"] == "standalone"
    assert "serviceWorker" not in c.get("/sw.js").text and c.get("/sw.js").status_code == 200
    assert c.get("/static/icon-512.png").status_code == 200


def test_seed_trip_and_hotel_dates():
    from tracker import seed, runner
    seed.main(); seed.main()  # idempotent
    owner = db.user_by_email("owner@example.com")
    trip = [a for a, _ in db.list_alerts(owner["id"]) if a.name.startswith("Wedding trip")]
    assert len(trip) == 4
    shanghai = next(a for a in trip if "Shanghai (" in a.name)
    results = [runner.check(a) for a in trip]
    assert all(not r["errors"] for r in results), results
    page = client_for("owner@example.com").get(f"/alerts/{shanghai.id}").text
    assert "Hotels in Shanghai" in page and "Jun 4 – 10, 2027" in page


def test_load_trip_button_admin_only():
    owner = client_for("owner@example.com")
    owner.post("/people/invite", data={"emails": "kid@example.com"})
    assert client_for("kid@example.com").post("/people/load-trip").status_code == 404
    owner.post("/people/load-trip")
    assert "Wedding trip 1/3" in owner.get("/").text


def test_serpapi_checked_once_a_day_unless_forced(monkeypatch):
    from tracker import runner
    from tracker.providers import serpapi
    calls = []
    monkeypatch.setattr(serpapi, "find_cash_deals", lambda a, insights=None: calls.append("cash") or [])
    monkeypatch.setattr(serpapi, "find_hotel_deals", lambda a: calls.append("hotel") or [])
    owner = db.user_by_email("owner@example.com")
    from tracker.models import Alert
    a = Alert(origin="PVG", destination="DAD", start_date="2027-06-09", end_date="2027-06-11", kind="cash",
              cabin="economy", max_fees=350, max_points=None, hotel_max_nightly=200, user_id=owner["id"])
    a.id = db.save_alert(a)
    runner.check(a); runner.check(a); runner.check(a)
    assert calls == ["cash", "hotel"]          # scheduled checks: once per day
    runner.check(a, force=True)
    assert calls == ["cash", "hotel", "cash", "hotel"]  # "Search again" always runs


def test_sign_in_with_code(capsys):
    db.add_invite("coder@example.com", None)
    c = TestClient(app)
    r = c.post("/login", data={"email": "coder@example.com"})
    assert 'name="code"' in r.text
    code = re.search(r"\[login for coder@example.com\] code (\d{6})", capsys.readouterr().out).group(1)
    wrong = "000000" if code != "000000" else "111111"
    assert c.post("/login/code", data={"email": "coder@example.com", "code": wrong}).status_code == 400
    ok = c.post("/login/code", data={"email": "coder@example.com", "code": code}, follow_redirects=False)
    assert ok.status_code == 303 and "ft_session" in ok.headers.get("set-cookie", "")
    assert "max-age=31536000" in ok.headers["set-cookie"].lower()
    # single use, and guessing is capped
    assert TestClient(app).post("/login/code", data={"email": "coder@example.com", "code": code}).status_code == 400


def test_code_guessing_locked_after_5_tries(capsys):
    db.add_invite("guess@example.com", None)
    c = TestClient(app)
    c.post("/login", data={"email": "guess@example.com"})
    code = re.search(r"\[login for guess@example.com\] code (\d{6})", capsys.readouterr().out).group(1)
    for i in range(5):
        c.post("/login/code", data={"email": "guess@example.com", "code": f"{(int(code) + i + 1) % 1000000:06d}"})
    assert c.post("/login/code", data={"email": "guess@example.com", "code": code}).status_code == 400


def test_privacy_page_is_public():
    r = TestClient(app).get("/privacy", follow_redirects=False)
    assert r.status_code == 200 and "Privacy policy" in r.text


def test_discord_webhook(monkeypatch):
    from tracker import notify
    from tracker.models import Alert, Deal
    sent = {}
    class R:
        def raise_for_status(self): return self
    monkeypatch.setattr(config, "DISCORD_WEBHOOK_URL", "https://discord.example/webhook")
    monkeypatch.setattr(notify.httpx, "post", lambda url, json=None, **k: sent.update(url=url, body=json) or R())
    a = Alert(origin="SFO", destination="PVG", start_date="2027-06-03", end_date="2027-06-05", name="Trip")
    d = Deal(kind="award", key="k", title="SFO → PVG · united · Business", date="2027-06-03", price_points=88000,
             price_cash=59, stops=0, carriers=["UA"], premium_pct=100, cabin="business", seats_left=2)
    assert "discord" in notify.send(a, [(7, d)], to_email="", is_admin=True)
    e = sent["body"]["embeds"][0]
    assert "88,000 pts" in e["description"] and e["url"].endswith("/deals/7") and "Trip" in sent["body"]["content"]
    sent.clear()
    assert "discord" not in notify.send(a, [(7, d)], to_email="", is_admin=False)  # family alerts don't post to your channel


def test_trip_groups_shared_alerts(monkeypatch):
    from tracker import notify, runner
    sent_invites = []
    monkeypatch.setattr(notify, "send_group_invite", lambda to, inviter, name: sent_invites.append(to))
    db.add_invite("planner@example.com", None)
    planner = client_for("planner@example.com")
    r = planner.post("/groups", data={"name": "Da Nang wedding"}, follow_redirects=True)
    assert "Da Nang wedding" in r.text and "organizer" in r.text
    gid = int(str(r.url).rstrip("/").split("/")[-1])
    # adding someone invites them to the app and the group
    r = planner.post(f"/groups/{gid}/members", data={"emails": "Aunt@Example.com, bad-email"}, follow_redirects=True)
    assert "aunt@example.com" in r.text and "invited" in r.text and sent_invites == ["aunt@example.com"]
    # shared alert: the form offers the group, and the alert shows for every member
    assert "Da Nang wedding group" in planner.get(f"/alerts/new?group_id={gid}").text
    planner.post("/alerts", data={**ALERT, "name": "Family flights", "group_id": str(gid)})
    aunt = client_for("aunt@example.com")
    home = aunt.get("/").text
    assert "Family flights" in home and "Da Nang wedding" in home
    a = [a for a, _ in db.list_alerts() if a.name == "Family flights"][0]
    assert a.group_id == gid
    assert aunt.get(f"/alerts/{a.id}").status_code == 200
    assert f'/alerts/{a.id}/edit' not in home  # members see it, only the creator edits
    assert aunt.post(f"/alerts/{a.id}/delete").status_code == 403
    # outsiders can't see the group or its alert, or share an alert with it
    db.add_invite("stranger2@example.com", None)
    other = client_for("stranger2@example.com")
    assert other.get(f"/groups/{gid}").status_code == 404 and other.get(f"/alerts/{a.id}").status_code == 404
    assert other.post("/alerts", data={**ALERT, "group_id": str(gid)}).status_code == 404
    # deal emails are opt-in: nobody gets one until they turn them on
    emails = []
    monkeypatch.setattr(notify, "_smtp_send", lambda to, subject, body: emails.append((to, subject)))
    monkeypatch.setattr(config, "SMTP_USER", "x"); monkeypatch.setattr(config, "SMTP_PASSWORD", "y")
    with db.conn() as cx:  # forget earlier results so this check counts as new deals
        cx.execute("DELETE FROM deals WHERE alert_id=?", (a.id,))
    runner.check(a, force=True)
    assert emails == []
    assert "Deal emails are off" in aunt.get("/").text
    aunt.post("/email-settings", data={"deal_emails": "on"})
    assert "Deal emails are on" in aunt.get("/").text and "📧" in aunt.get(f"/groups/{gid}").text
    with db.conn() as cx:
        cx.execute("DELETE FROM deals WHERE alert_id=?", (a.id,))
    runner.check(a, force=True)
    assert {e[0] for e in emails} == {"aunt@example.com"}
    assert all("[Da Nang wedding]" in s for _, s in emails)
    planner.post("/email-settings", data={})  # unticked box = off
    assert not db.wants_deal_emails("planner@example.com")
    # only the creator renames; members can leave; creator can't be removed
    assert aunt.post(f"/groups/{gid}/rename", data={"name": "x"}).status_code == 403
    assert aunt.post(f"/groups/{gid}/remove", data={"email": "planner@example.com"}).status_code in (400, 403)
    aunt.post(f"/groups/{gid}/remove", data={"email": "aunt@example.com"})
    assert "Family flights" not in aunt.get("/").text and aunt.get(f"/groups/{gid}").status_code == 404
    planner.post(f"/groups/{gid}/delete")
    assert db.get_group(gid) is None and "Family flights" in planner.get("/").text  # alert stays with its creator


def test_discord_group_key_link_post_and_stop(monkeypatch):
    from tracker import discord_bot, discord_gateway, notify, runner
    from tracker.models import Alert
    monkeypatch.setattr(config, "DISCORD_BOT_TOKEN", "bot-token")
    posts = []
    monkeypatch.setattr(discord_bot, "post", lambda ch, content, embeds=None: posts.append((ch, content, embeds)))
    db.add_invite("dc@example.com", None)
    c = client_for("dc@example.com")
    gid = int(str(c.post("/groups", data={"name": "Tokyo crew"}, follow_redirects=True).url).rstrip("/").split("/")[-1])
    page = c.post(f"/groups/{gid}/key", follow_redirects=True).text
    key = discord_bot.KEY_RE.search(page).group(0)
    assert TestClient(app).post("/api/discord/link", json={"key": key}).status_code in (404, 405)  # old bridge is gone
    link = lambda: discord_gateway.handle(f"here you go {key.lower()}", "123456789", "trip-chat", False)
    assert "Tokyo crew" in link()
    assert "#trip-chat" in c.get(f"/groups/{gid}").text
    # a new shared-alert deal posts only the important flights (no hotels, no cached) to the linked channel
    monkeypatch.setattr(notify, "send", lambda *a, **k: [])
    from tracker.providers import cash, mock
    def live_like(alert, insights=None, errors=None, paid=True):  # sample deals, minus the "sample" mark
        out = mock.mock_cash_deals(alert)
        for d in out:
            d.extra.pop("sample", None)
        return out
    monkeypatch.setattr(cash, "find_cash_deals", live_like)
    a = Alert(origin="SFO", destination="HND", start_date="2027-02-10", end_date="2027-02-10", kind="cash",
              cabin="economy", max_fees=5000, max_points=None, hotel_max_nightly=900, user_id=db.user_by_email("dc@example.com")["id"],
              group_id=gid)
    a.id = db.save_alert(a)
    runner.check(a, force=True)
    assert posts and posts[0][0] == "123456789" and "Tokyo crew" in posts[0][1] and len(posts[0][2]) <= 3
    assert all("night" not in e["description"] for e in posts[0][2])
    # "@clawdbot stop"
    assert discord_bot.is_stop({"content": "<@42> stop", "mentions": [{"id": "42"}]}, "42")
    assert not discord_bot.is_stop({"content": "<@42> don't stop the deals", "mentions": [{"id": "42"}]}, "42")
    assert not discord_bot.is_stop({"content": "stop", "mentions": []}, "42")
    assert "stopped" in discord_gateway.handle("<@42> stop", "123456789", "trip-chat", True) and not discord_bot.links_for(gid)
    # turning the key off: it can't link anymore
    link()
    c.post(f"/groups/{gid}/key/revoke")
    assert not discord_bot.links_for(gid)
    assert "isn't valid" in link()
    # outsiders can't make keys for a group they're not in
    db.add_invite("nosy@example.com", None)
    assert client_for("nosy@example.com").post(f"/groups/{gid}/key").status_code == 404


def test_discord_stop_polling(monkeypatch):
    from tracker import discord_bot
    monkeypatch.setattr(config, "DISCORD_BOT_TOKEN", "bot-token")
    with db.conn() as cx:
        gid = cx.execute("INSERT INTO trip_groups(name, owner_id, created_at) VALUES('Poll group', 1, ?)", (db.now(),)).lastrowid
        cx.execute("INSERT INTO discord_links(channel_id, group_id, channel_name, linked_at, key) VALUES('777', ?, 'x', '2026-12-01 00:00:00', 'k')", (gid,))
    db.set_setting("discord_bot_id", "42")
    posts = []
    monkeypatch.setattr(discord_bot, "post", lambda ch, content, embeds=None: posts.append(ch))

    class R:
        def __init__(self, data): self.data = data
        def raise_for_status(self): return self
        def json(self): return self.data
    msgs = [{"content": "<@42> stop", "mentions": [{"id": "42"}], "timestamp": "2026-12-05T10:00:00+00:00"}]
    monkeypatch.setattr(discord_bot.httpx, "get", lambda *a, **k: R(msgs))
    assert discord_bot.poll_stops() == ["777"] and posts == ["777"] and not discord_bot.links_for(gid)


def test_clawdbot_gateway_replies():
    from tracker import discord_bot, discord_gateway
    with db.conn() as cx:
        gid = cx.execute("INSERT INTO trip_groups(name, owner_id, created_at) VALUES('Osaka crew', 1, ?)", (db.now(),)).lastrowid
    db.make_key(gid, "FT-AAAA-BBBB-CCCC", 1)
    assert "Linked!" in discord_gateway.handle("our key: ft-aaaa-bbbb-cccc", "555", "osaka", False)
    assert [l["channel_id"] for l in discord_bot.links_for(gid)] == ["555"]
    assert discord_gateway.handle("just chatting", "555", "osaka", False) is None
    assert "make a Discord key" in discord_gateway.handle("<@99> hi", "555", "osaka", True)
    assert "stopped posting **Osaka crew**" in discord_gateway.handle("<@99> stop", "555", "osaka", True)
    assert not discord_bot.links_for(gid)
    assert "isn't valid" in discord_gateway.handle("FT-ZZZZ-ZZZZ-ZZZZ", "555", "osaka", False)


def test_clawdbot_chat_uses_claude_with_group_data_and_caps(monkeypatch):
    from types import SimpleNamespace as NS
    from tracker import chat, config, discord_gateway
    from tracker.models import Alert, Deal
    with db.conn() as cx:
        gid = cx.execute("INSERT INTO trip_groups(name, owner_id, created_at) VALUES('Tokyo gang', 1, ?)", (db.now(),)).lastrowid
        other = cx.execute("INSERT INTO trip_groups(name, owner_id, created_at) VALUES('Secret trip', 1, ?)", (db.now(),)).lastrowid
    a = Alert(origin="SFO", destination="HND", start_date="2027-04-01", end_date="2027-04-10", name="Cherry blossoms")
    a.group_id = gid
    aid = db.save_alert(a)
    db.upsert_deals(aid, [Deal(kind="award", key="k1", title="SFO-HND ANA business", date="2027-04-03",
                               price_points=85000, price_cash=120, program="aeroplan", cabin="business")])
    b = Alert(origin="SFO", destination="LHR", start_date="2027-05-01", end_date="2027-05-10", name="Hidden London")
    b.group_id = other
    db.save_alert(b)
    db.make_key(gid, "FT-TOKY-OGAN-GXXX", 1)
    discord_gateway.handle("FT-TOKY-OGAN-GXXX", "900", "tokyo", False)

    calls = []
    def create(**kw):
        calls.append(kw)
        return NS(stop_reason="end_turn", content=[NS(type="thinking", thinking=""),
                                                  NS(type="text", text="Cheapest is 85,000 Aeroplan points.")])
    monkeypatch.setattr(chat, "_client", lambda: NS(beta=NS(messages=NS(create=create))))
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(config, "CLAUDE_DAILY_MESSAGES", 3)
    monkeypatch.setattr(config, "CLAUDE_PERSON_DAILY", 2)

    # stop and keys still work without Claude; other mentions go to Claude
    assert discord_gateway.handle("<@99> what's the cheapest to Tokyo?", "900", "tokyo", True, "Amy", "u1") \
        == "Cheapest is 85,000 Aeroplan points."
    kw = calls[0]
    sent = kw["messages"][-1]["content"]
    assert "Cherry blossoms" in sent and "85000" in sent and "Hidden London" not in sent and "Amy says" in sent
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default" and kw["output_config"] == {"effort": "low"}
    assert "can't book" in kw["system"]

    # follow-ups carry short history (without the old data block)
    discord_gateway.handle("<@99> and in economy?", "900", "tokyo", True, "Amy", "u1")
    hist = calls[1]["messages"]
    assert len(hist) == 3 and "tracker_data" not in hist[0]["content"]

    # per-person cap, then the daily cap
    assert "used up your questions" in discord_gateway.handle("<@99> one more", "900", "tokyo", True, "Amy", "u1")
    discord_gateway.handle("<@99> hi", "900", "tokyo", True, "Ben", "u2")
    assert "today's chat limit" in discord_gateway.handle("<@99> hi", "900", "tokyo", True, "Cy", "u3")
    assert len(calls) == 3

    # unlinked channel: Claude is told there's no group; refusals get a short reply
    monkeypatch.setattr(config, "CLAUDE_DAILY_MESSAGES", 50)
    monkeypatch.setattr(chat, "_client", lambda: NS(beta=NS(messages=NS(
        create=lambda **kw: calls.append(kw) or NS(stop_reason="refusal", content=[])))))
    assert "can't help" in discord_gateway.handle("<@99> hey", "901", "general", True, "Dee", "u4")
    assert '"group": null' in calls[-1]["messages"][-1]["content"]

    # haiku: no fallback parameter
    monkeypatch.setattr(config, "CLAUDE_MODEL", "claude-haiku-5-5")
    discord_gateway.handle("<@99> hey", "901", "general", True, "Dee", "u4")
    assert "fallbacks" not in calls[-1]


def test_nearby_airports_and_direct_only():
    from tracker import airports
    assert [n["code"] for n in airports.nearby("SFO")] == ["OAK", "SJC", "SMF"]
    assert [n["code"] for n in airports.nearby("HND")] == ["NRT"]
    assert [n["code"] for n in airports.nearby("DAD")] == ["HUI"]  # not all of Vietnam
    c = client_for("owner@example.com")
    assert [n["code"] for n in c.get("/api/airports/nearby", params={"q": "Tokyo Haneda, Japan (HND)"}).json()["nearby"]] == ["NRT"]
    r = c.post("/alerts", data={"origin": "SFO", "origin_nearby": ["OAK", "SJC", "XX1"], "destination": "HND",
                                "destination_nearby": "NRT", "direct_only": "true", "max_stops": "1",
                                "start_date": "2027-04-01", "kind": "cash", "cabin": "economy", "cash_budget": "900"},
               follow_redirects=False)
    a = db.get_alert(int(r.headers["location"].rsplit("/", 1)[1]))
    assert (a.origin, a.destination, a.max_stops) == ("SFO,OAK,SJC", "HND,NRT", 0)
    form = c.get(f"/alerts/{a.id}/edit").text
    assert 'id="direct_only" checked' in form
    assert 'id="direct_only" checked' in c.get("/alerts/new", params={"direct_only": "true"}).text
    a.max_stops = 1
    db.save_alert(a)
    assert "Direct only (" in c.get(f"/alerts/{a.id}").text


def test_clawdbot_searches_any_route_hotels_and_web(monkeypatch):
    import json as _json
    from types import SimpleNamespace as NS
    from tracker import chat, config, discord_gateway
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(config, "CLAUDE_WEB_SEARCHES", 1)
    calls, script = [], []

    def create(**kw):
        calls.append({**kw, "messages": list(kw["messages"])})
        return script.pop(0)
    monkeypatch.setattr(chat, "_client", lambda: NS(beta=NS(messages=NS(create=create))))
    flight_args = {"origin": "SFO", "destination": "Shanghai", "date": "2027-06-01", "end_date": "2027-06-30",
                   "pay_with": "cash", "cabin": "economy", "max_stops": None, "travelers": 1}
    hotel_args = {"city": "Hoi An", "check_in": "2027-06-10", "check_out": "2027-06-14", "max_per_night": None,
                  "min_rating": 4.0, "guests": 2}
    script += [
        NS(stop_reason="pause_turn", content=[NS(type="server_tool_use")], container=NS(id="cnt_1"),
           usage=NS(server_tool_use=NS(web_search_requests=1))),
        NS(stop_reason="tool_use", container=None, usage=None, content=[
            NS(type="tool_use", id="t1", name="search_flights", input=flight_args),
            NS(type="tool_use", id="t2", name="search_hotels", input=hotel_args)]),
        NS(stop_reason="end_turn", container=None, usage=None, content=[NS(type="text", text="Cheapest is $5xx on UA.")]),
    ]
    reply = discord_gateway.handle("<@99> cheapest SFO to Shanghai in June? and hotels in Hoi An", "990", "x", True, "Hoka", "u9")
    assert reply == "Cheapest is $5xx on UA."
    names = [t.get("name") for t in calls[0]["tools"]]
    assert names == ["search_flights", "search_hotels", "web_search"]
    assert calls[1]["container"] == "cnt_1" and calls[1]["messages"][-1]["role"] == "assistant"  # paused turn sent back
    results = calls[2]["messages"][-1]["content"]
    flights = _json.loads(results[0]["content"])
    hotels = _json.loads(results[1]["content"])
    assert flights["searched"]["from"] == "SFO" and flights["searched"]["to"] == "PVG,SHA" and flights["results"]
    assert flights["searched"]["dates"] == "2027-06-01 to 2027-06-30"
    assert hotels["searched"]["city"] == "Hoi An" and hotels["results"]
    # web search allowance used up: the tool is no longer offered
    script.append(NS(stop_reason="end_turn", container=None, usage=None, content=[NS(type="text", text="ok")]))
    discord_gateway.handle("<@99> thanks", "990", "x", True, "Hoka", "u9")
    assert [t.get("name") for t in calls[-1]["tools"]] == ["search_flights", "search_hotels"]
    # bad input comes back as an error for Claude, not a crash
    assert "error" in chat.search_flights({**flight_args, "origin": "Atlantis"})
    assert "error" in chat.search_hotels({**hotel_args, "check_out": "2027-06-09"})


def test_seats_left_shown_everywhere():
    from tracker import notify
    from tracker.models import Deal
    d = Deal(kind="award", key="s1", title="SFO-PVG UA", date="2027-06-03", price_points=80000, price_cash=50,
             seats_left=1, stops=0)
    assert notify.seats_text(d, 2) == "1 seat left (not enough for 2)"
    assert "1 seat left (not enough for 2)" in notify.describe(d, 2)
    from tracker.models import Alert
    a = Alert(origin="SFO", destination="PVG", start_date="2027-06-03", end_date="2027-06-03", travelers=2)
    assert "1 seat left" in notify.deal_embeds([(1, d)], a)[0]["description"]
    c = client_for("owner@example.com")
    r = c.post("/alerts", data={**ALERT, "travelers": "2"}, follow_redirects=True)
    assert "seat" in r.text and "left" in r.text  # sample award deals carry seat counts
    deal = r.text.split('href="/deals/')[1].split('"')[0]
    assert "left" in c.get(f"/deals/{deal}").text


def test_deal_emails_to_confirmed_other_address(monkeypatch):
    from urllib.parse import unquote
    db.add_invite("cousin@example.com", None)
    c = client_for("cousin@example.com")
    c.post("/email-settings", data={"deal_emails": "on"})
    assert db.deal_recipients(["cousin@example.com"]) == ["cousin@example.com"]
    assert "#email-settings" in c.post("/email-settings/address", data={"alt_email": "nope"}, follow_redirects=False).headers["location"]
    r = c.post("/email-settings/address", data={"alt_email": "Cousin.Personal@Example.org"}, follow_redirects=False)
    loc = r.headers["location"]
    assert "email_msg=dev" in loc  # no SMTP in tests: the link is shown on screen
    link = unquote(loc.split("dev_link=")[1].split("#")[0])
    # not confirmed yet: still the approved address
    assert db.deal_recipients(["cousin@example.com"]) == ["cousin@example.com"]
    assert "Waiting for you to click" in c.get("/").text
    # a second request right away is throttled
    assert "email_msg=wait" in c.post("/email-settings/address", data={"alt_email": "x@example.org"}, follow_redirects=False).headers["location"]
    from fastapi.testclient import TestClient
    from tracker.app import app as _app
    anon = TestClient(_app)  # the other inbox may be on another device, not signed in
    assert anon.get(link.replace("http://localhost:8000", "")).status_code == 200
    assert anon.get(link.replace("http://localhost:8000", "")).status_code == 400  # single use
    assert db.deal_recipients(["cousin@example.com"]) == ["cousin.personal@example.org"]
    assert "Sending to cousin.personal@example.org" in c.get("/").text
    # opted out: nothing goes anywhere; back to the sign-in address when removed
    c.post("/email-settings", data={})
    assert db.deal_recipients(["cousin@example.com"]) == []
    c.post("/email-settings", data={"deal_emails": "on"})
    c.post("/email-settings/address/remove")
    assert db.deal_recipients(["cousin@example.com"]) == ["cousin@example.com"]
    assert anon.get("/email-settings/confirm?token=bogus").status_code == 400


def test_deal_rating():
    from datetime import date
    from tracker import rating, predict
    from tracker.models import Alert, Deal, Segment
    a = Alert(origin="SFO", destination="NRT", start_date="2027-03-10", end_date="2027-03-12", kind="award", cabin="business")
    long_seg = [Segment("NH7", "SFO", "NRT", "", "", distance=5100)]
    cheap = Deal(kind="award", key="a", title="x", date="2027-03-10", price_points=55000, price_cash=40, cabin="business",
                 stops=0, premium_pct=100, segments=long_seg)
    dear = Deal(kind="award", key="b", title="y", date="2027-03-10", price_points=120000, price_cash=450, cabin="business",
                stops=2, premium_pct=60, segments=long_seg)
    r1, r2 = rating.rate(cheap, a, {"typical": None, "history": []}), rating.rate(dear, a, {"typical": None, "history": []})
    assert r1["tone"] == "great" and r1["score"] >= 80 and "Nonstop" in r1["why"]
    assert r2["tone"] == "pricey" and any("High taxes" in w for w in r2["why"]) and any("60%" in w for w in r2["why"])
    # cash: Google's typical range wins, then our own history, else "not rated yet"
    c = Alert(origin="SFO", destination="HND", start_date="2027-03-10", end_date="2027-03-10", kind="cash", cabin="economy")
    fare = Deal(kind="cash", key="c", title="z", date="2027-03-10", price_cash=600, stops=1)
    assert rating.rate(fare, c, {"typical": (700.0, 900.0), "history": []})["tone"] in ("great", "good")
    assert "Below Google's usual" in rating.rate(fare, c, {"typical": (700.0, 900.0), "history": []})["why"][0]
    assert rating.rate(fare, c, {"typical": None, "history": []})["label"] == "Not rated yet"
    hist = rating.rate(fare, c, {"typical": None, "history": [500.0, 550, 600, 650, 700]})
    assert "this route usually costs" in hist["why"][0] and hist["tone"] == "fair"
    # history from the database feeds the context
    with db.conn() as cx:
        for i, v in enumerate([800, 820, 760, 900, 850, 790]):
            cx.execute("INSERT INTO route_prices(route, observed_on, travel_date, value) VALUES(?,?,?,?)",
                       (predict.route_key(c), date.today().isoformat(), f"2027-03-{10 + i % 3:02d}", v))
    assert len(rating.context(c)["history"]) >= 6
    assert rating.rate(Deal(kind="hotel", key="h", title="h", date="2027-03-10", price_cash=100), c) is None


def test_points_transfer_guide_per_flight():
    from tracker import transfers, chat, booking
    from tracker.models import Deal
    g = transfers.guide("lifemiles", 87000, 2)
    banks = [o["bank"] for o in g["options"]]
    assert g["program"] == "Avianca LifeMiles" and g["miles_needed"] == 174000
    assert "Amex Membership Rewards" in banks and "Chase Ultimate Rewards" not in banks
    assert all(o["bank_points"] == 174000 for o in g["options"])
    e = {o["bank"]: o for o in transfers.guide("emirates", 72500)["options"]}
    assert e["Amex Membership Rewards"]["ratio"] == "1,000 → 800" and e["Amex Membership Rewards"]["bank_points"] == 91000
    assert e["Bilt Rewards"]["bank_points"] == 73000  # rounded up to whole thousands
    assert transfers.guide("eurobonus")["options"] == [] and transfers.guide("nope") is None
    # every program we can link to has a transfer entry
    assert set(booking.PROGRAM_SEARCH) <= set(transfers.PROGRAMS)
    d = Deal(kind="award", key="x", title="SFO-NRT", date="2027-06-03", program="united", price_points=80000)
    assert "Chase Ultimate Rewards 1:1" in chat._deal_line(d)["transfer_from"]
    c = client_for("owner@example.com")
    r = c.post("/alerts", data=ALERT, follow_redirects=True)
    pages = [c.get(f"/deals/{i}").text for i in {h.split('"')[0] for h in r.text.split('href="/deals/')[1:]}]
    award = [p for p in pages if "Pay with credit card points" in p]
    assert award and all("Transfers can't be undone" in p or "No US bank" in p for p in award)
    assert "Aeroplan" not in award[0] or "Chase Ultimate Rewards" in award[0]


def test_cabin_time_breakdown():
    from tracker import cabin_time, notify
    from tracker.models import Deal, Segment as S
    segs = [S("NH7", "SFO", "NRT", "2027-06-03T08:00", "2027-06-04T11:30", cabin="business"),   # 11h30 local times
            S("NH9", "NRT", "PVG", "2027-06-04T15:00", "2027-06-04T17:30", cabin="economy")]    # 3h30 (JST -> CST)
    b = cabin_time.breakdown(segs)
    assert [(p["cabin"], p["minutes"], p["pct"]) for p in b["parts"]] == [("business", 690, 77), ("economy", 210, 23)]
    assert not b["estimated"] and cabin_time.hm(690) == "11h 30m"
    # reported durations win; missing times fall back to a distance estimate
    assert cabin_time.leg_minutes(S("X", "SFO", "LAX", "", "", duration_min=75)) == (75.0, False)
    m, est = cabin_time.leg_minutes(S("X", "SFO", "NRT", "", "", cabin="business"))
    assert est and 600 < m < 750
    d = Deal(kind="award", key="k", title="SFO-PVG", date="2027-06-03", price_points=80000, cabin="business",
             premium_pct=82, segments=segs)
    assert cabin_time.short(d) == "77% business by time" and "77% business by time" in notify.describe(d)
    assert cabin_time.short(Deal(kind="award", key="k", title="t", date="d", cabin="business", premium_pct=82)) == "82% business by distance"
    c = client_for("owner@example.com")
    r = c.post("/alerts", data=ALERT, follow_redirects=True)
    assert "by time" in r.text
    deal = r.text.split('href="/deals/')[1].split('"')[0]
    assert "Time in each cabin" in c.get(f"/deals/{deal}").text
