"""Web UI.  Run:  uvicorn tracker.app:app --reload   then open http://localhost:8000"""
from __future__ import annotations
import html
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from . import predict, airports, auth, chat, config, db, discord_bot, notify, runner
from .models import Alert, CABINS
from .notify import describe

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=str(HERE / "templates"))
templates.env.globals.update(describe=describe, config=config, airport_label=airports.label,
                             city=lambda code: airports.CITY_OF.get(code, code))
templates.env.filters["ord_"] = ord


def nice_date(iso: str, with_year: bool = False) -> str:
    try:
        d = date.fromisoformat(iso[:10])
    except (ValueError, TypeError):
        return iso or ""
    out = f"{d:%a, %b} {d.day}"
    return f"{out}, {d.year}" if with_year else out


def date_range(a: str, b: str) -> str:
    if not b or a == b:
        return nice_date(a, True)
    da, db_ = date.fromisoformat(a), date.fromisoformat(b)
    if da.year == db_.year and da.month == db_.month:
        return f"{da:%b} {da.day} – {db_.day}, {db_.year}"
    return f"{da:%b} {da.day} – {db_:%b} {db_.day}, {db_.year}"


def hhmm(ts: str) -> str:
    """'2027-06-17T13:05' or '2027-06-17 13:05' -> '1:05 PM'"""
    t = (ts or "").replace("T", " ")[11:16]
    if len(t) != 5:
        return ""
    h, m = int(t[:2]), t[3:]
    return f"{(h % 12) or 12}:{m} {'AM' if h < 12 else 'PM'}"


def best_deal(rows, kind):
    flights = [r for r in rows if r[1].kind != "hotel"]
    if not flights:
        return None
    key = (lambda r: (r[1].price_points or 0, r[1].price_cash or 0)) if kind == "award" else (lambda r: r[1].price_cash or 0)
    return min(flights, key=key)


templates.env.filters.update(nice_date=nice_date, hhmm=hhmm)
templates.env.globals.update(date_range=date_range)

DEFAULT_POINTS = {"economy": 60000, "premium": 90000, "business": 160000, "first": 250000}


def _poller():
    while True:
        time.sleep(5)
        try:
            runner.check_all()
        except Exception as e:  # never let the background loop die
            print("poll error:", e)
        time.sleep(config.CHECK_INTERVAL_MINUTES * 60)


def _stop_watcher():
    """Every few minutes: look for "@clawdbot stop" in linked Discord channels (works with the PC off)."""
    from . import discord_bot
    while True:
        time.sleep(180)
        try:
            discord_bot.poll_stops()
        except Exception as e:
            print("discord stop check error:", e)


@asynccontextmanager
async def lifespan(_):
    if config.BASE_URL.startswith("https") and config.SECRET_KEY == "dev-only-change-me":
        raise RuntimeError("Set SECRET_KEY to a long random value before running on the internet.")
    for email in config.ADMIN_EMAILS:  # make sure the owner can always sign in
        db.add_invite(email, None)
    try:
        from . import seed
        seed.auto_watches()
    except Exception as e:
        print("route watches not added:", e)
    if config.CHECK_INTERVAL_MINUTES > 0:
        threading.Thread(target=_poller, daemon=True).start()
    if config.DISCORD_BOT_TOKEN:
        threading.Thread(target=_stop_watcher, daemon=True).start()  # backup "stop" check over the REST API
        if config.DISCORD_GATEWAY:
            from . import discord_gateway
            discord_gateway.start(config.DISCORD_BOT_TOKEN)
    yield

app = FastAPI(title="Flight Tracker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")


class NeedLogin(Exception):
    pass


@app.exception_handler(NeedLogin)
def _to_login(request: Request, exc: NeedLogin):
    return RedirectResponse("/login", status_code=303)


def me(request: Request):
    user = auth.current_user(request)
    if not user:
        raise NeedLogin()
    return user


def page(request: Request, name: str, ctx: dict | None = None, status: int = 200):
    ctx = dict(ctx or {})
    ctx.setdefault("user", auth.current_user(request))
    return templates.TemplateResponse(request, name, ctx, status_code=status)


def own_alert(user, alert_id: int) -> Alert:
    """Alerts you can see: your own, ones shared with a trip group you're in, or any (admin)."""
    a = db.get_alert(alert_id)
    if not a:
        raise HTTPException(404)
    if a.user_id == user["id"] or user["is_admin"]:
        return a
    if a.group_id and db.is_group_member(a.group_id, user["email"]):
        return a
    raise HTTPException(404)


def can_change(user, a: Alert) -> bool:
    """Edit/delete: whoever made it, the group's creator, or an admin."""
    if a.user_id == user["id"] or user["is_admin"]:
        return True
    g = db.get_group(a.group_id) if a.group_id else None
    return bool(g and g["owner_id"] == user["id"])


def editable_alert(user, alert_id: int) -> Alert:
    a = own_alert(user, alert_id)
    if not can_change(user, a):
        raise HTTPException(403)
    return a


def member_group(user, group_id: int):
    g = db.get_group(group_id)
    if not g or not (db.is_group_member(group_id, user["email"]) or user["is_admin"]):
        raise HTTPException(404)
    return g


def display_name(user) -> str:
    return user["name"].split(" ")[0] if user["name"] else user["email"]


def own_deal(user, deal_id: int):
    found = db.get_deal(deal_id)
    if not found:
        raise HTTPException(404)
    own_alert(user, found[0])
    return found


def _opt_int(v):
    v = str(v or "").replace(",", "").strip()
    return int(float(v)) if v else None


def _opt_float(v):
    v = str(v or "").replace(",", "").replace("$", "").strip()
    return float(v) if v else None


# ---- app shell: PWA bits ----------------------------------------------------

@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(HERE / "static" / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(HERE / "static" / "sw.js", media_type="application/javascript",
                        headers={"Service-Worker-Allowed": "/"})


@app.get("/privacy", response_class=HTMLResponse)
def privacy(request: Request):
    """Public page Google requires before the sign-in screen can be published."""
    return page(request, "privacy.html")


@app.get("/healthz", response_class=PlainTextResponse)
def healthz():
    return "ok"


# ---- sign in ----------------------------------------------------------------

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if auth.current_user(request):
        return RedirectResponse("/", status_code=303)
    return page(request, "login.html", {"google": auth.google_enabled()})


@app.post("/login", response_class=HTMLResponse)
def login_send(request: Request, email: str = Form(...)):
    email = email.strip().lower()
    dev_link = auth.send_login_link(email)
    # Same message whether or not they're invited, so the page doesn't reveal who is.
    return page(request, "login.html", {"google": auth.google_enabled(), "sent_to": email, "dev_link": dev_link})


@app.post("/login/code", response_class=HTMLResponse)
def login_code(request: Request, email: str = Form(...), code: str = Form(...)):
    email = email.strip().lower()
    if not auth.verify_login_code(email, code):
        return page(request, "login.html", {"google": auth.google_enabled(), "sent_to": email,
                    "error": "That code didn't work. Check the newest email, or request a new code."}, 400)
    uid = auth.sign_in(email)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(auth.COOKIE, auth.make_session(uid), **auth.cookie_kwargs())
    return r


@app.get("/login/verify")
def login_verify(request: Request, token: str = ""):
    email = auth.verify_login_token(token)
    if not email:
        return page(request, "login.html", {"google": auth.google_enabled(),
                                            "error": "That sign-in link has expired or was already used. Request a new one."}, 400)
    uid = auth.sign_in(email)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(auth.COOKIE, auth.make_session(uid), **auth.cookie_kwargs())
    return r


@app.get("/auth/google")
def google_start():
    if not auth.google_enabled():
        raise HTTPException(404)
    state = secrets.token_urlsafe(16)
    r = RedirectResponse(auth.google_auth_url(state), status_code=303)
    r.set_cookie("ft_oauth_state", state, max_age=600, httponly=True, samesite="lax",
                 secure=config.BASE_URL.startswith("https"))
    return r


@app.get("/auth/google/callback")
def google_callback(request: Request, code: str = "", state: str = ""):
    if not state or state != request.cookies.get("ft_oauth_state"):
        return page(request, "login.html", {"google": True, "error": "Sign-in timed out. Please try again."}, 400)
    try:
        info = auth.google_exchange(code)
    except Exception:
        return page(request, "login.html", {"google": True, "error": "Google sign-in didn't work. Please try again."}, 400)
    if not auth.may_sign_in(info["email"]):
        return page(request, "login.html", {"google": True, "error":
                    f"{info['email']} hasn't been invited yet. Ask the person who shared this app to add you."}, 403)
    uid = auth.sign_in(info["email"], info["name"])
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(auth.COOKIE, auth.make_session(uid), **auth.cookie_kwargs())
    r.delete_cookie("ft_oauth_state")
    return r


@app.post("/logout")
def logout():
    r = RedirectResponse("/login", status_code=303)
    r.delete_cookie(auth.COOKIE)
    return r


# ---- people (admin) ---------------------------------------------------------

@app.get("/people", response_class=HTMLResponse)
def people(request: Request):
    user = me(request)
    if not user["is_admin"]:
        raise HTTPException(404)
    from . import budget
    return page(request, "people.html", {"users": db.list_users(), "invites": db.list_invites(), "usage": budget.summary(),
                                         "bot_secret": discord_bot.bot_secret(), "bot_on": discord_bot.enabled(),
                                         "chat_on": chat.enabled(), "chat_model": config.CLAUDE_MODEL,
                                         "chat_used": chat.used_today(), "chat_limit": config.CLAUDE_DAILY_MESSAGES,
                                         "chat_search": config.CLAUDE_SEARCH, "chat_paid": chat._used("claude_paid"),
                                         "chat_paid_limit": config.CLAUDE_PAID_SEARCHES, "chat_web": chat._used("claude_web"),
                                         "chat_web_limit": config.CLAUDE_WEB_SEARCHES})


@app.post("/people/invite")
def invite(request: Request, emails: str = Form(...)):
    user = me(request)
    if not user["is_admin"]:
        raise HTTPException(404)
    for e in emails.replace(";", ",").replace("\n", ",").split(","):
        if "@" in e:
            db.add_invite(e, user["id"])
    return RedirectResponse("/people", status_code=303)


@app.post("/people/uninvite")
def uninvite(request: Request, email: str = Form(...)):
    user = me(request)
    if not user["is_admin"]:
        raise HTTPException(404)
    if not auth.is_admin_email(email):
        db.remove_invite(email)
    return RedirectResponse("/people", status_code=303)


@app.post("/people/load-trip")
def load_trip(request: Request):
    """Admin shortcut: add the preset trip alerts from seed.py to your own account."""
    user = me(request)
    if not user["is_admin"]:
        raise HTTPException(404)
    from . import seed
    seed.main(user["email"])
    return RedirectResponse("/", status_code=303)


@app.post("/people/load-watches")
def load_watches(request: Request):
    """Admin shortcut: add the Japan route history watches from seed.py to your own account."""
    user = me(request)
    if not user["is_admin"]:
        raise HTTPException(404)
    from . import seed
    seed.add_watches(user["email"])
    return RedirectResponse("/", status_code=303)


# ---- trip groups --------------------------------------------------------------

@app.get("/groups", response_class=HTMLResponse)
def groups_page(request: Request):
    user = me(request)
    return page(request, "groups.html", {"groups": db.groups_for(user["email"])})


@app.post("/groups")
def create_group(request: Request, name: str = Form(...)):
    user = me(request)
    gid = db.create_group(name, user["id"], user["email"])
    return RedirectResponse(f"/groups/{gid}", status_code=303)


@app.get("/groups/{group_id}", response_class=HTMLResponse)
def group_page(request: Request, group_id: int):
    user = me(request)
    g = member_group(user, group_id)
    alerts = [(a, last) for a, last in db.list_alerts(user["id"]) if a.group_id == group_id]
    best = {a.id: best_deal(db.deals_for(a.id), a.kind) for a, _ in alerts}
    owner = db.get_user(g["owner_id"])
    return page(request, "group.html", {"g": g, "members": db.group_members(group_id),
                                        "emails_on": set(db.opted_in(db.group_emails(group_id))), "alerts": alerts, "best": best,
                                        "owner_email": owner["email"] if owner else "",
                                        "is_owner": g["owner_id"] == user["id"] or bool(user["is_admin"]),
                                        "added": request.query_params.get("added", ""),
                                        "key": db.active_key(group_id), "discord_links": discord_bot.links_for(group_id),
                                        "bot_on": discord_bot.enabled()})


@app.post("/groups/{group_id}/members")
def add_members(request: Request, group_id: int, emails: str = Form(...)):
    """Any member can add people. Adding someone also lets them sign in to the app."""
    from . import notify
    user = me(request)
    g = member_group(user, group_id)
    added = 0
    for e in emails.replace(";", ",").replace("\n", ",").replace(" ", ",").split(","):
        e = e.strip().lower()
        if "@" in e and "." in e.split("@")[-1] and db.add_group_member(group_id, e, user["id"]):
            db.add_invite(e, user["id"])
            added += 1
            try:
                notify.send_group_invite(e, display_name(user), g["name"])
            except Exception as ex:
                print("group invite email failed:", ex)
    return RedirectResponse(f"/groups/{group_id}?added={added}", status_code=303)


@app.post("/groups/{group_id}/remove")
def remove_member(request: Request, group_id: int, email: str = Form(...)):
    """The group's creator can remove anyone; anyone else can remove themselves (leave)."""
    user = me(request)
    g = member_group(user, group_id)
    email = email.lower().strip()
    owner = db.get_user(g["owner_id"])
    if owner and email == owner["email"]:
        raise HTTPException(400)  # the creator deletes the group instead of leaving it
    leaving = email == user["email"]
    if not leaving and g["owner_id"] != user["id"] and not user["is_admin"]:
        raise HTTPException(403)
    db.remove_group_member(group_id, email)
    return RedirectResponse("/groups" if leaving else f"/groups/{group_id}", status_code=303)


@app.post("/groups/{group_id}/key")
def group_key(request: Request, group_id: int):
    """Make (or replace) the group's Discord key. Anyone in the group can; the old key stops working."""
    user = me(request)
    member_group(user, group_id)
    db.make_key(group_id, discord_bot.new_key(), user["id"])
    return RedirectResponse(f"/groups/{group_id}#discord", status_code=303)


@app.post("/groups/{group_id}/key/revoke")
def group_key_revoke(request: Request, group_id: int):
    user = me(request)
    member_group(user, group_id)
    db.revoke_key(group_id)
    return RedirectResponse(f"/groups/{group_id}#discord", status_code=303)


@app.post("/groups/{group_id}/discord/unlink")
def group_unlink(request: Request, group_id: int, channel_id: str = Form(...)):
    user = me(request)
    member_group(user, group_id)
    if any(l["channel_id"] == channel_id for l in discord_bot.links_for(group_id)):
        discord_bot.unlink(channel_id)
    return RedirectResponse(f"/groups/{group_id}#discord", status_code=303)


# ---- API for clawdbot (the Discord bot) -----------------------------------------------------------

def _bot_auth(request: Request):
    if not secrets.compare_digest(request.headers.get("x-bot-secret", ""), discord_bot.bot_secret()):
        raise HTTPException(403, "bad bot secret")


@app.post("/api/discord/link")
async def api_discord_link(request: Request):
    """Clawdbot saw a group key in a channel. Body: {"key": "FT-...", "channel_id": "...", "channel_name": "..."}."""
    _bot_auth(request)
    body = await request.json()
    key = discord_bot.KEY_RE.search(str(body.get("key", "")).upper())
    channel = str(body.get("channel_id", "")).strip()
    if not key or not channel.isdigit():
        return JSONResponse({"ok": False, "message": "That doesn't look like a group key."}, status_code=400)
    g = discord_bot.link(key.group(0), channel, str(body.get("channel_name", ""))[:100])
    if not g:
        return JSONResponse({"ok": False, "message": "That key isn't valid or was turned off on the group page."},
                            status_code=404)
    return {"ok": True, "group": g["name"],
            "message": f"Linked! I'll post important flight deals for {g['name']} here. Say \"@clawdbot stop\" to turn it off."}


@app.post("/api/discord/stop")
async def api_discord_stop(request: Request):
    _bot_auth(request)
    body = await request.json()
    g = discord_bot.unlink(str(body.get("channel_id", "")).strip())
    if not g:
        return {"ok": True, "message": "This channel wasn't getting any trip deals."}
    return {"ok": True, "message": f"Okay, I stopped posting {g['name']} deals here. Post the group key again to turn it back on."}


@app.post("/groups/{group_id}/rename")
def rename_group(request: Request, group_id: int, name: str = Form(...)):
    user = me(request)
    g = member_group(user, group_id)
    if g["owner_id"] != user["id"] and not user["is_admin"]:
        raise HTTPException(403)
    db.rename_group(group_id, name)
    return RedirectResponse(f"/groups/{group_id}", status_code=303)


@app.post("/groups/{group_id}/delete")
def delete_group(request: Request, group_id: int):
    user = me(request)
    g = member_group(user, group_id)
    if g["owner_id"] != user["id"] and not user["is_admin"]:
        raise HTTPException(403)
    db.delete_group(group_id)
    return RedirectResponse("/groups", status_code=303)


# ---- alerts -----------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = me(request)
    everything = db.list_alerts(user["id"])
    alerts = [(a, last) for a, last in everything if not a.history_watch]
    watches = [(a, last) for a, last in everything if a.history_watch]
    best = {a.id: best_deal(db.deals_for(a.id), a.kind) for a, _ in alerts}
    groups = {g["id"]: g for g in db.groups_for(user["email"])}
    return page(request, "index.html", {"groups": groups, "can_change": {a.id: can_change(user, a) for a, _ in everything},
        "alerts": alerts, "best": best, "airport_options": airports.options(), "today": date.today().isoformat(),
        "predictions": predict.visible([a.id for a, _ in alerts]), "alert_by_id": {a.id: a for a, _ in alerts},
        "watches": watches, "deal_emails": db.wants_deal_emails(user["email"]), "prefs": db.email_prefs(user["email"]),
        "email_msg": request.query_params.get("email_msg", ""),
        "dev_link": request.query_params.get("dev_link", "") if not (config.SMTP_USER and config.SMTP_PASSWORD) else "",
        "sample_mode": not config.SEATS_AERO_API_KEY or not config.SERPAPI_API_KEY,
    })


@app.get("/email-settings")
def email_settings_page(request: Request):
    me(request)
    return RedirectResponse("/#email-settings", 303)


@app.post("/email-settings")
async def email_settings(request: Request):
    user = me(request)
    f = await request.form()
    db.set_deal_emails(user["email"], f.get("deal_emails") == "on")
    back = f.get("back") or "/"
    return RedirectResponse(back if back.startswith("/") and not back.startswith("//") else "/", 303)


@app.post("/email-settings/address")
async def alt_email_start(request: Request):
    """Send deal emails to another address, after a link sent there confirms it."""
    user = me(request)
    f = await request.form()
    alt = (f.get("alt_email") or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", alt) or len(alt) > 200:
        return RedirectResponse("/?email_msg=bad#email-settings", 303)
    if alt == user["email"].lower():
        db.clear_alt_email(user["email"])
        return RedirectResponse("/?email_msg=same#email-settings", 303)
    prefs = db.email_prefs(user["email"])
    if prefs.get("alt_sent_at") and prefs["alt_sent_at"] > auth._utc(-2):  # one link per 2 minutes
        return RedirectResponse("/?email_msg=wait#email-settings", 303)
    token = secrets.token_urlsafe(32)
    db.start_alt_email(user["email"], alt, auth._hash(token), auth._utc(3 * 24 * 60))
    link = f"{config.BASE_URL}/email-settings/confirm?token={token}"
    if not notify.send_alt_confirm(alt, user["name"] or user["email"], link):
        return RedirectResponse("/?email_msg=dev&dev_link=" + quote(link) + "#email-settings", 303)
    return RedirectResponse("/?email_msg=sent#email-settings", 303)


@app.get("/email-settings/confirm", response_class=HTMLResponse)
def alt_email_confirm(request: Request, token: str = ""):
    """Opened from the other inbox, maybe on another device, so it doesn't need a sign-in: the link is the proof."""
    addr = db.confirm_alt_email(auth._hash(token))
    msg = (f"Done! Deal emails will now go to {addr}." if addr
           else "That link didn't work. It may have expired or been used already. Ask for a new one on the home page.")
    return HTMLResponse(f"<!doctype html><meta name=viewport content='width=device-width'><title>Flight Tracker</title>"
                        f"<body style='font-family:system-ui;max-width:520px;margin:60px auto;padding:0 20px'>"
                        f"<h2>Flight Tracker</h2><p>{html.escape(msg)}</p><p><a href='/'>Open Flight Tracker</a></p></body>",
                        status_code=200 if addr else 400)


@app.post("/email-settings/address/remove")
def alt_email_remove(request: Request):
    user = me(request)
    db.clear_alt_email(user["email"])
    return RedirectResponse("/?email_msg=removed#email-settings", 303)


@app.get("/api/airports/nearby")
def nearby_airports(q: str = ""):
    """Nearby airports for what someone typed in the From/To box (used by the alert form)."""
    codes = airports.parse(q)
    return {"codes": codes.split(",") if codes else [], "nearby": airports.nearby(codes)}


def _codes_label(codes: str) -> str:
    return ", ".join(codes.split(",")) if "," in codes else airports.label(codes)


def _form_ctx(a: Alert | None, error: str = "", raw: dict | None = None, groups=None) -> dict:
    """Values for the guided form: defaults, then the alert being edited, then what was just typed."""
    v = {"kind": "award", "cabin": "business", "travelers": 1, "max_stops": "1", "min_premium_pct": 75,
         "max_points": "", "max_fees": 200, "cash_budget": "", "want_hotels": "", "hotel_max_nightly": 250,
         "hotel_min_rating": 4.0, "notify_email": "true", "start_date": "", "end_date": ""}
    if a:
        v.update({k: val for k, val in a.as_dict().items() if val is not None})
        v["origin"], v["destination"] = _codes_label(a.origin), _codes_label(a.destination)
        v["max_stops"] = "any" if a.max_stops is None else str(a.max_stops)
        v["want_hotels"] = "true" if a.hotel_max_nightly else ""
        v["notify_email"] = "true" if a.notify_email else ""
        v["notify_push"] = "true" if a.notify_push else ""
        v["notify_sms"] = "true" if a.notify_sms else ""
        if a.kind == "cash":
            v["cash_budget"], v["max_fees"] = a.max_fees or "", 200
    v["group_id"] = str(a.group_id) if a and a.group_id else ""
    if raw:
        v.update(raw)
    return {"a": a, "v": v, "groups": groups or [], "cabins": CABINS, "airport_options": airports.options(), "error": error,
            "default_points": DEFAULT_POINTS, "today": date.today().isoformat()}


def _with_nearby(codes: str, extra: list) -> str:
    """Add the nearby airports someone ticked (only real airport codes, max 6 airports per side)."""
    if not codes:
        return ""
    out = codes.split(",")
    for c in extra:
        c = str(c).strip().upper()
        if c in airports.BY_CODE and c not in out:
            out.append(c)
    return ",".join(out[:6])


@app.get("/alerts/new", response_class=HTMLResponse)
def new_alert(request: Request):
    """Also reached from the home page's search bar, which pre-fills the first questions."""
    user = me(request)
    keys = ("origin", "destination", "start_date", "end_date", "kind", "group_id")
    prefill = {k: request.query_params[k] for k in keys if request.query_params.get(k)}
    if request.query_params.get("direct_only") == "true":
        prefill["max_stops"] = "0"
    if prefill.get("kind") == "cash":
        prefill.setdefault("cabin", "economy")
    return page(request, "form.html", _form_ctx(None, raw=prefill, groups=db.groups_for(user["email"])))


@app.get("/alerts/{alert_id}/edit", response_class=HTMLResponse)
def edit_alert(request: Request, alert_id: int):
    user = me(request)
    a = editable_alert(user, alert_id)
    return page(request, "form.html", _form_ctx(a, groups=db.groups_for(user["email"])))


@app.post("/alerts", response_class=HTMLResponse)
async def save_alert(request: Request):
    user = me(request)
    form = await request.form()
    f = dict(form)
    existing = editable_alert(user, int(f["id"])) if f.get("id") else None
    group_id = _opt_int(f.get("group_id"))
    if group_id:
        member_group(user, group_id)  # can only share with a group you're in

    origin = _with_nearby(airports.parse(f.get("origin", "")), form.getlist("origin_nearby"))
    destination = _with_nearby(airports.parse(f.get("destination", "")), form.getlist("destination_nearby"))
    kind = "cash" if f.get("kind") == "cash" else "award"
    cabin = f.get("cabin") if f.get("cabin") in CABINS else ("business" if kind == "award" else "economy")
    errors = []
    if not origin:
        errors.append("We couldn't find the airport you're leaving from. Try a city name or a 3-letter code like SFO.")
    if not destination:
        errors.append("We couldn't find where you're going. Try a city name or a 3-letter code like DAD.")
    start, end = f.get("start_date", ""), f.get("end_date", "") or f.get("start_date", "")
    if not start:
        errors.append("Pick the earliest day you could leave.")
    elif end < start:
        errors.append("The latest day to leave must be on or after the earliest day.")
    budget = _opt_float(f.get("cash_budget"))
    if kind == "cash" and not budget:
        errors.append("Tell us the most you'd pay, so we only alert you about good fares.")
    want_hotels = f.get("want_hotels") == "true"
    if errors:
        return page(request, "form.html", _form_ctx(existing, " ".join(errors), f, db.groups_for(user["email"])), 400)

    max_stops = "0" if f.get("direct_only") == "true" else f.get("max_stops", "1")
    a = Alert(
        id=existing.id if existing else None, user_id=existing.user_id if existing else user["id"], group_id=group_id,
        history_watch=existing.history_watch if existing else False,
        name=f.get("name", "").strip(), kind=kind, cabin=cabin,
        origin=origin, destination=destination, start_date=start, end_date=end,
        travelers=max(1, min(9, _opt_int(f.get("travelers")) or 1)),
        max_stops=None if max_stops == "any" else _opt_int(max_stops),
        min_premium_pct=_opt_int(f.get("min_premium_pct")) if f.get("min_premium_pct") else (75 if kind == "award" else 0),
        max_points=(_opt_int(f.get("max_points")) or DEFAULT_POINTS[cabin]) if kind == "award" else None,
        max_fees=(_opt_float(f.get("max_fees")) if f.get("max_fees") else 200.0) if kind == "award" else budget,
        airlines=f.get("airlines", "").upper().replace(" ", ""), programs=f.get("programs", "").lower().replace(" ", ""),
        hotel_max_nightly=_opt_float(f.get("hotel_max_nightly")) or 250.0 if want_hotels else None,
        hotel_min_rating=_opt_float(f.get("hotel_min_rating")) or 4.0,
        hotel_check_in=f.get("hotel_check_in", "") if want_hotels else "",
        hotel_check_out=f.get("hotel_check_out", "") if want_hotels else "",
        hotel_city=f.get("hotel_city", "").strip(),
        notify_email=f.get("notify_email", "true") == "true",
        notify_push=f.get("notify_push") == "true", notify_sms=f.get("notify_sms") == "true",
    )
    a.id = db.save_alert(a)
    runner.check(a, force=True)
    return RedirectResponse(f"/alerts/{a.id}", status_code=303)


@app.post("/alerts/{alert_id}/delete")
def delete_alert(request: Request, alert_id: int):
    editable_alert(me(request), alert_id)
    db.delete_alert(alert_id)
    return RedirectResponse("/", status_code=303)


@app.post("/alerts/{alert_id}/check")
def search_again(request: Request, alert_id: int):
    a = own_alert(me(request), alert_id)
    runner.check(a, force=True)
    return RedirectResponse(f"/alerts/{alert_id}", status_code=303)


@app.get("/alerts/{alert_id}", response_class=HTMLResponse)
def alert_results(request: Request, alert_id: int):
    user = me(request)
    a = own_alert(user, alert_id)
    rows = db.deals_for(alert_id, fresh_hours=24 * 8 if a.history_watch else 50)
    flights = sorted([r for r in rows if r[1].kind != "hotel"],
                     key=lambda r: (r[1].price_points or 0, r[1].price_cash or 0))
    hotels = sorted([r for r in rows if r[1].kind == "hotel"], key=lambda r: r[1].price_cash or 0)
    group = db.get_group(a.group_id) if a.group_id else None
    return page(request, "results.html", {"a": a, "flights": flights, "hotels": hotels, "group": group,
                                          "editable": can_change(user, a) and not a.history_watch,
                                          "predictions": predict.visible([a.id]), "chart": predict.chart(a)})


@app.get("/deals/{deal_id}", response_class=HTMLResponse)
def deal_page(request: Request, deal_id: int):
    alert_id, d = own_deal(me(request), deal_id)
    a = db.get_alert(alert_id)
    group = db.get_group(a.group_id) if a and a.group_id else None
    return page(request, "deal.html", {"d": d, "deal_id": deal_id, "alert_id": alert_id, "group": group,
                                       "travelers": a.travelers if a else 1,
                                       "votes": db.approvals_for_deal(deal_id) if group else []})


@app.post("/deals/{deal_id}/approve", response_class=HTMLResponse)
def approve(request: Request, deal_id: int, confirm: bool = Form(False)):
    """Approval only records your decision and opens the booking page.
    It never submits a purchase or spends points."""
    user = me(request)
    alert_id, d = own_deal(user, deal_id)
    if not confirm:
        return RedirectResponse(f"/deals/{deal_id}?need_confirm=1", status_code=303)
    db.record_approval(deal_id, "approved", describe(d), user["id"])
    return page(request, "handoff.html", {"d": d, "deal_id": deal_id, "alert_id": alert_id})


@app.post("/deals/{deal_id}/skip")
def skip(request: Request, deal_id: int):
    user = me(request)
    alert_id, _ = own_deal(user, deal_id)
    db.record_approval(deal_id, "skipped", user_id=user["id"])
    return RedirectResponse(f"/alerts/{alert_id}", status_code=303)


@app.get("/approvals", response_class=HTMLResponse)
def approvals(request: Request):
    user = me(request)
    return page(request, "approvals.html", {"rows": db.approvals(user["id"])})
