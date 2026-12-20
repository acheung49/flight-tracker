"""How good is a deal? A 0-100 score and a plain label (Great / Good / Fair / Pricey) with the reasons.

What a price is compared against, best first:
  cash fares:   Google Flights' "typical price" range for the trip (from SerpApi/SearchApi), then this route's
                own price history (ours plus Google's ~60 days), else no rating yet.
  points seats: this route's own history of points prices, else typical saver prices for the cabin and
                distance (the anchors below).
Then small nudges: nonstop, extra stops, a mostly lower cabin on an award, high award fees.
Hotels aren't rated. Everything here only reads data; nothing is booked."""
from __future__ import annotations
import statistics
from datetime import date, timedelta
from . import db, predict
from .models import Alert, Deal

# Typical one-way saver prices per person (points), short (< 3,000 miles) and long haul.
AWARD_ANCHORS = {"economy": (15000, 35000), "premium": (25000, 55000),
                 "business": (40000, 85000), "first": (60000, 120000)}
HIGH_FEES = 300          # award taxes and fees per person above this cost points of score
MIN_HISTORY = 5          # price points needed before the route's own history counts

LABELS = [(80, "Great deal", "great"), (60, "Good price", "good"), (40, "Fair price", "fair"), (0, "Pricey", "pricey")]


def context(alert: Alert) -> dict:
    """Comparison data for one alert, gathered once and reused for every deal it found."""
    ctx: dict = {"typical": None, "history": []}
    if alert.kind == "cash" and alert.id:
        ins = predict.insights_for(alert.id) or {}
        tr = ins.get("typical_price_range")
        if tr and len(tr) >= 2 and tr[0] and tr[1]:
            ctx["typical"] = (float(tr[0]), float(tr[1]))
    since = (date.today() - timedelta(days=120)).isoformat()
    try:
        start = date.fromisoformat(alert.start_date)
        end = date.fromisoformat(alert.end_date or alert.start_date)
        lo, hi = (start - timedelta(days=30)).isoformat(), (end + timedelta(days=30)).isoformat()
    except ValueError:
        return ctx
    with db.conn() as c:
        rows = c.execute("SELECT value FROM route_prices WHERE route=? AND observed_on>=? AND travel_date BETWEEN ? AND ?",
                         (predict.route_key(alert), since, lo, hi)).fetchall()
    ctx["history"] = sorted(r["value"] for r in rows if r["value"])
    return ctx


def _miles(d: Deal) -> int:
    return sum(s.distance or 0 for s in d.segments)


def _label(score: int) -> tuple[str, str]:
    for floor, text, tone in LABELS:
        if score >= floor:
            return text, tone
    return LABELS[-1][1], LABELS[-1][2]


def _score_from_ratio(ratio: float) -> float:
    """60% of the usual price scores 100, the usual price 50, 140% of it 0."""
    return max(0.0, min(100.0, 100 - (ratio - 0.6) * 125))


def rate(d: Deal, alert: Alert, ctx: dict | None = None) -> dict | None:
    if d.kind == "hotel":
        return None
    ctx = ctx if ctx is not None else context(alert)
    why: list[str] = []
    hist = ctx.get("history") or []
    if d.kind == "cash":
        price = d.price_cash
        if not price:
            return None
        typical = ctx.get("typical")
        if typical:
            lo, hi = typical
            mid = (lo + hi) / 2
            ratio = price / mid
            if price < lo:
                why.append(f"Below Google's usual ${lo:,.0f}–${hi:,.0f} for this trip")
            elif price > hi:
                why.append(f"Above Google's usual ${lo:,.0f}–${hi:,.0f} for this trip")
            else:
                why.append(f"Inside Google's usual ${lo:,.0f}–${hi:,.0f} for this trip")
        elif len(hist) >= MIN_HISTORY:
            med = statistics.median(hist)
            ratio = price / med
            why.append(f"{_pct(ratio)} the ${med:,.0f} this route usually costs (from {len(hist)} prices we've seen)")
        else:
            return {"score": None, "label": "Not rated yet", "tone": "none",
                    "why": ["We need a few more price checks on this route to compare against."]}
    else:
        price = d.price_points
        if not price:
            return None
        if len(hist) >= MIN_HISTORY:
            med = statistics.median(hist)
            ratio = price / med
            why.append(f"{_pct(ratio)} the {med:,.0f} points this route usually costs (from {len(hist)} prices we've seen)")
        else:
            cabin = d.cabin if d.cabin in AWARD_ANCHORS else alert.cabin if alert.cabin in AWARD_ANCHORS else "business"
            miles = _miles(d)
            long_haul = miles >= 3000 or not miles
            anchor = AWARD_ANCHORS[cabin][1 if long_haul else 0]
            ratio = price / anchor
            haul = "long-haul" if long_haul else "shorter"
            why.append(f"{_pct(ratio)} a typical {anchor:,} points for a {haul} {cabin} saver seat")
    score = _score_from_ratio(ratio)

    if d.stops == 0:
        score += 5
        why.append("Nonstop")
    elif d.stops >= 2:
        score -= 5 * (d.stops - 1)
        why.append(f"{d.stops} stops")
    if d.kind == "award":
        if d.premium_pct is not None and d.premium_pct < 75:
            score -= 10
            why.append(f"Only {d.premium_pct:.0f}% of the distance is in {d.cabin}")
        per_person_fees = d.price_cash or 0
        if per_person_fees > HIGH_FEES:
            score -= 10
            why.append(f"High taxes and fees (${per_person_fees:,.0f})")
    if hist and len(hist) >= MIN_HISTORY and price <= hist[0]:
        score += 5
        why.append("Lowest price we've seen for these dates")
    if d.extra.get("cached"):
        why.append("Cached price: check the live fare before booking")
    if d.seats_left and d.seats_left < alert.travelers:
        why.append(f"Only {d.seats_left} seat{'s' if d.seats_left > 1 else ''} left for {alert.travelers} travelers")
    score = int(round(max(0, min(100, score))))
    label, tone = _label(score)
    return {"score": score, "label": label, "tone": tone, "why": why}


def _pct(ratio: float) -> str:
    diff = round((1 - ratio) * 100)
    if abs(diff) < 3:
        return "About the same as"
    return f"{abs(diff)}% {'below' if diff > 0 else 'above'}"


def rate_all(rows, alert: Alert) -> dict:
    """{deal id: rating} for (id, deal, ...) rows of one alert."""
    ctx = context(alert)
    return {r[0]: rate(r[1], alert, ctx) for r in rows}
