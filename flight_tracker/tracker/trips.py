"""Trip planner data: day-by-day plans, private to whoever made them or shared with one trip group.

The planner page (templates/planner.html, static/planner*.js) works in the browser and saves here.
Everyone in the group can edit a shared plan, so what one person sends is shown on other people's
screens: clean() keeps only known fields in known shapes and drops everything else."""
from __future__ import annotations
import json
import math
import re
from datetime import date
import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from . import auth, db

MAX_PLACES, MAX_DAYS, MAX_TRIPS = 500, 60, 200
MAX_SHEET = 10 * 1024 * 1024
MODES = {"walk", "transit", "drive", "bike"}
IDEAL = {"any", "early", "morning", "midday", "afternoon", "sunset", "evening"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_ID = re.compile(r"[A-Za-z0-9_-]{1,24}")
_TIME = re.compile(r"([01]\d|2[0-4]):[0-5]\d")
_OSM = re.compile(r"[NWR]\d{1,15}")
_SHEET_ID = re.compile(r"[A-Za-z0-9_-]{20,120}")

router = APIRouter()


# ---- what a plan may contain ----------------------------------------------------

def _text(v, limit: int) -> str:
    return v[:limit] if isinstance(v, str) else ""


def _num(v, low: float, high: float):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v if low <= v <= high and math.isfinite(v) else None


def _int(v, low: int, high: int, default: int) -> int:
    n = _num(v, -1e9, 1e9)
    return default if n is None else max(low, min(high, round(n)))


def _time(v, default: str = "") -> str:
    return v if isinstance(v, str) and _TIME.fullmatch(v) else default


def _date(v) -> str | None:
    try:
        return v if isinstance(v, str) and len(v) == 10 and date.fromisoformat(v).isoformat() == v else None
    except ValueError:
        return None


def _place(p: dict) -> dict:
    lat, lng = _num(p.get("lat"), -90, 90), _num(p.get("lng"), -180, 180)
    if lat is None or lng is None:
        lat = lng = None
    ideal, osm, stay = p.get("ideal"), p.get("osm"), p.get("stay")
    out = {"id": p["id"], "type": _text(p.get("type"), 80), "name": _text(p.get("name"), 200), "addr": _text(p.get("addr"), 400),
           "lat": lat, "lng": lng, "day": _int(p.get("day"), 0, MAX_DAYS, 0), "hours": _text(p.get("hours"), 400),
           "ideal": ideal if isinstance(ideal, str) and ideal in IDEAL else _time(ideal, "any"),
           "dur": _int(p.get("dur"), 0, 1440, 60), "notes": _text(p.get("notes"), 4000)}
    if isinstance(osm, str) and _OSM.fullmatch(osm):
        out["osm"] = osm
    if p.get("grp"):
        out["grp"] = _text(p["grp"], 80)
    if p.get("must") is True:
        out["must"] = True
    if p.get("book") is True:
        out["book"] = True
    if p.get("check") is True or p.get("check") == "area":
        out["check"] = p["check"]
    if isinstance(stay, dict) and _date(stay.get("in")) and _date(stay.get("out")):
        out["stay"] = {"in": stay["in"], "out": stay["out"]}
    return out


def clean(data) -> dict:
    """A plan with only the fields the planner uses. Raises 422 when it isn't a plan at all."""
    if not isinstance(data, dict) or not _date(data.get("start")) or not isinstance(data.get("places"), list):
        raise HTTPException(422, "That isn't a trip plan.")
    places, seen = [], set()
    for p in data["places"]:
        if isinstance(p, dict) and isinstance(p.get("id"), str) and _ID.fullmatch(p["id"]) and p["id"] not in seen:
            seen.add(p["id"])
            places.append(_place(p))
    if len(places) > MAX_PLACES:
        raise HTTPException(422, f"A trip can hold up to {MAX_PLACES} places.")
    legs = {}
    for k, leg in (data["legs"] if isinstance(data.get("legs"), dict) else {}).items():
        a, _, b = k.partition(">")
        if a in seen and b in seen and isinstance(leg, dict) and isinstance(leg.get("mode"), str) and leg["mode"] in MODES:
            minutes = _num(leg.get("min"), 0, 10000)
            legs[k] = {"mode": leg["mode"], **({} if minutes is None else {"min": minutes})}
    starts = {k: v for k, v in (data["starts"] if isinstance(data.get("starts"), dict) else {}).items()
              if re.fullmatch(r"[1-9]\d?", k) and _time(v)}
    base = {k: v for k, v in (data["base"] if isinstance(data.get("base"), dict) else {}).items()
            if re.fullmatch(r"[1-9]\d?", k) and isinstance(v, str) and v in seen}  # the hotel picked for a day
    events = [{"date": e["date"], "time": _time(e.get("time")), "text": _text(e.get("text"), 400)}
              for e in (data["events"] if isinstance(data.get("events"), list) else [])[:500]
              if isinstance(e, dict) and _date(e.get("date"))]
    walk = _num(data.get("walkMax"), 0, 50)
    far = data.get("far")
    return {"name": _text(data.get("name"), 120).strip() or "Untitled trip", "start": data["start"],
            "days": _int(data.get("days"), 1, MAX_DAYS, 3), "dayStart": _time(data.get("dayStart"), "09:00"), "starts": starts, "base": base,
            "far": far if isinstance(far, str) and far in MODES else "transit", "walkMax": 1.5 if walk is None else walk,
            "legs": legs, "events": events, "places": places}


# ---- who may do what --------------------------------------------------------------

def person(request: Request):
    """The signed-in person. Only this app's own pages may call these addresses."""
    if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        raise HTTPException(403)
    if request.method in ("POST", "PUT") and not request.headers.get("content-type", "").startswith("application/json"):
        raise HTTPException(415)
    user = auth.current_user(request)
    if not user:
        raise HTTPException(401, "Please sign in again.")
    return user


def visible(user, trip_id: int):
    t = db.get_itinerary(trip_id, user)
    if not t:
        raise HTTPException(404)
    return t


def can_manage(user, t) -> bool:
    """Share or delete: whoever made it, or the organizer of the group it's shared with."""
    return user["id"] in (t["user_id"], t["group_owner"])


def _name(name, email) -> str:
    return name.split(" ")[0] if name else email or "someone"


def record(user, t) -> dict:
    return {"id": str(t["id"]), "version": t["version"], "data": json.loads(t["data"]), "group_id": t["group_id"],
            "group": t["group_name"], "mine": t["user_id"] == user["id"], "owner": _name(t["owner_name"], t["owner_email"]),
            "can_manage": can_manage(user, t),
            "by": None if t["updated_by"] == user["id"] else _name(t["by_name"], t["by_email"])}


def _group_id(user, v) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or not db.is_group_member(v, user["email"]):
        raise HTTPException(403, "You're not in that group.")
    return v


def reply(data, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/api/trips")
def list_trips(user=Depends(person)):
    return reply({"trips": [record(user, t) for t in db.itineraries_for(user)],
                  "groups": [{"id": g["id"], "name": g["name"]} for g in db.groups_for(user["email"])]})


@router.get("/api/trips/versions")
def trip_versions(user=Depends(person)):
    """Small enough to ask often: tells an open planner whether anything changed."""
    return reply(db.itinerary_versions(user))


@router.post("/api/trips")
def create_trip(user=Depends(person), body: dict = Body(...)):
    if sum(t["user_id"] == user["id"] for t in db.itineraries_for(user)) >= MAX_TRIPS:
        raise HTTPException(422, f"You can keep up to {MAX_TRIPS} trips. Delete one first.")
    trip_id = db.add_itinerary(user["id"], clean(body.get("data")), _group_id(user, body.get("group_id")))
    return reply(record(user, visible(user, trip_id)), 201)


@router.put("/api/trips/{trip_id}")
def save_trip(trip_id: int, user=Depends(person), body: dict = Body(...)):
    """409 with the current plan when someone else saved in the meantime; the planner combines the two and tries again."""
    visible(user, trip_id)
    saved = db.save_itinerary(trip_id, clean(body.get("data")), _int(body.get("version"), 0, 10**9, 0), user["id"])
    return reply(record(user, visible(user, trip_id)), 200 if saved else 409)


@router.post("/api/trips/{trip_id}/share")
def share_trip(trip_id: int, user=Depends(person), body: dict = Body(...)):
    if not can_manage(user, visible(user, trip_id)):
        raise HTTPException(403)
    db.share_itinerary(trip_id, _group_id(user, body.get("group_id")))
    t = db.get_itinerary(trip_id, user)  # gone for a group organizer who hands it back to its owner
    return reply(record(user, t) if t else None)


@router.delete("/api/trips/{trip_id}")
def delete_trip(trip_id: int, user=Depends(person)):
    if not can_manage(user, visible(user, trip_id)):
        raise HTTPException(403)
    db.delete_itinerary(trip_id)
    return reply(None)


# ---- Google Sheets ------------------------------------------------------------------

@router.get("/api/sheet")
def sheet(id: str = "", pub: str = "", user=Depends(person)):
    """Downloads a link-shared Google Sheet as .xlsx, because Google doesn't let web pages do that.
    Takes only a sheet id, never an address, so it can't be pointed at anything else."""
    key = id or pub
    if not _SHEET_ID.fullmatch(key):
        raise HTTPException(400, "That is not a sheet id.")
    url = (f"https://docs.google.com/spreadsheets/d/{key}/export?format=xlsx" if id
           else f"https://docs.google.com/spreadsheets/d/e/{key}/pub?output=xlsx")
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=30) as r:
            # a private sheet answers with a sign-in page instead of a file
            if r.status_code != 200 or "spreadsheetml" not in r.headers.get("content-type", ""):
                raise HTTPException(404, "That sheet isn't shared with a link.")
            data = bytearray()
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_SHEET:
                    raise HTTPException(413, "That sheet is too large.")
    except httpx.HTTPError:
        raise HTTPException(502, "Google Sheets didn't answer. Try again in a moment.")
    return Response(bytes(data), media_type=XLSX, headers={"Cache-Control": "no-store"})
