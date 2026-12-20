"""How much of a trip's flying time is spent in each cabin.

seats.aero's MixedCabinPct is by distance; this is by time in the air, which is what
people feel on a long flight. Each leg's time comes from, in order: the duration the
source reports, the departure and arrival times converted with each airport's time
zone, or (when times are missing or don't add up) an estimate from the distance."""
from __future__ import annotations
import math
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

CABIN_ORDER = ["first", "business", "premium", "economy"]
CABIN_NAMES = {"first": "First", "business": "Business", "premium": "Premium economy", "economy": "Economy"}


@lru_cache(maxsize=1)
def _airports() -> dict:
    try:
        import airportsdata
        return airportsdata.load("IATA")
    except Exception:
        return {}


def _miles(a: str, b: str) -> float:
    A, B = _airports().get(a), _airports().get(b)
    if not A or not B:
        return 0.0
    la1, lo1, la2, lo2 = map(math.radians, (A["lat"], A["lon"], B["lat"], B["lon"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def _estimate(miles: float) -> float:
    """Rough block time: ~500 mph cruise plus ~40 minutes for taxi, climb and descent."""
    return miles / 500 * 60 + 40 if miles else 0.0


def _parse(ts: str) -> datetime | None:
    ts = (ts or "").strip().replace(" ", "T")
    if len(ts) < 16:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _local(dt: datetime, code: str) -> datetime | None:
    tz = (_airports().get(code) or {}).get("tz")
    if not tz:
        return None
    try:
        return dt.replace(tzinfo=None).replace(tzinfo=ZoneInfo(tz))
    except Exception:
        return None


def leg_minutes(seg) -> tuple[float, bool]:
    """(minutes in the air, estimated?) for one segment."""
    if getattr(seg, "duration_min", 0):
        return float(seg.duration_min), False
    miles = seg.distance or _miles(seg.origin, seg.destination)
    guess = _estimate(miles)
    dep, arr = _parse(seg.departs_at), _parse(seg.arrives_at)
    candidates = []
    if dep and arr:
        # Read the clock times as local time at each airport (what airline sites show)...
        ld, la = _local(dep, seg.origin), _local(arr, seg.destination)
        if ld and la:
            candidates.append((la - ld).total_seconds() / 60)
        # ...or as the same clock (UTC, or both carrying an offset).
        if dep.tzinfo or arr.tzinfo or not (ld and la):
            d2 = dep if dep.tzinfo else dep.replace(tzinfo=timezone.utc)
            a2 = arr if arr.tzinfo else arr.replace(tzinfo=timezone.utc)
            candidates.append((a2 - d2).total_seconds() / 60)
    good = [m for m in candidates if 20 <= m <= 20 * 60 and (not guess or 0.5 * guess <= m <= 1.6 * guess)]
    if good:
        return (min(good, key=lambda m: abs(m - guess)) if guess else good[0]), False
    return guess, True


def breakdown(segments) -> dict | None:
    """{'parts': [{'cabin','name','minutes','pct'}], 'estimated': bool, 'total_min'} or None."""
    totals, estimated = {}, False
    for s in segments or []:
        m, est = leg_minutes(s)
        if m <= 0:
            continue
        estimated |= est
        c = (s.cabin or "economy").lower()
        c = "premium" if c.startswith("premium") else c if c in CABIN_NAMES else "economy"
        totals[c] = totals.get(c, 0) + m
    total = sum(totals.values())
    if not total:
        return None
    parts = [{"cabin": c, "name": CABIN_NAMES[c], "minutes": round(totals[c]),
              "pct": round(100 * totals[c] / total)} for c in CABIN_ORDER if c in totals]
    drift = 100 - sum(p["pct"] for p in parts)     # keep the shares adding up to 100
    max(parts, key=lambda p: p["minutes"])["pct"] += drift
    return {"parts": parts, "estimated": estimated, "total_min": round(total), "mixed": len(parts) > 1}


def text(segments) -> str:
    """'82% business, 18% economy (by time in the air)'."""
    b = breakdown(segments)
    if not b:
        return ""
    return ", ".join(f"{p['pct']}% {p['name'].lower()}" for p in b["parts"]) + " by time in the air" + \
        (" (estimated)" if b["estimated"] else "")


def hm(minutes: float) -> str:
    m = int(round(minutes or 0))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def short(d) -> str:
    """Share of flying time in the deal's own cabin, e.g. '77% business by time'.
    Falls back to the source's distance-based share when there are no legs."""
    b = breakdown(d.segments) if d.segments else None
    cab = (d.cabin or "").lower()
    cab = "premium" if cab.startswith("premium") else cab
    if b:
        pct = next((p["pct"] for p in b["parts"] if p["cabin"] == cab), 0 if cab in CABIN_NAMES else None)
        if pct is not None:
            return f"{pct}% {CABIN_NAMES[cab].lower()} by time"
    if d.premium_pct is not None:
        return f"{d.premium_pct:.0f}% {d.cabin} by distance"
    return ""
