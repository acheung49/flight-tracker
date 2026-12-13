"""Price predictions: "this route may get cheaper soon".

Every prediction is a guess and is labelled as one. It is built from:
  1. Google Flights price insights that come back free with each SerpApi cash search
     (typical price range for the route, and recent price history),
  2. the prices this tracker has seen itself while watching the alert,
  3. well-known yearly fare-sale seasons,
  4. recent travel headlines (news.py), which only nudge a prediction, never make one alone.

Life of a prediction: open -> "hit" (the price reached the target) or "missed" (the window
ended first). Finished ones stay on screen for PREDICTION_KEEP_DAYS with a banner, then retire.
No extra paid API calls are made here."""
from __future__ import annotations
import json
from datetime import date, datetime, timedelta, timezone
from . import config, db
from .models import Alert, Deal

# (name, (month, day) start, (month, day) end). Patterns, not promises.
SALE_SEASONS = [
    ("January fare sales", (1, 2), (1, 31)),
    ("late-summer fare sales", (8, 15), (9, 15)),
    ("Black Friday and Travel Tuesday sales", (11, 20), (12, 3)),
]
MIN_LEAD_DAYS = 21          # prices rarely fall in the last three weeks, so stop predicting there
MAX_WINDOW_DAYS = 60
COOLDOWN_DAYS = 7           # after a prediction ends, wait before making another for the same alert


def unit_for(alert: Alert) -> str:
    return "pts" if alert.kind == "award" else "usd"


def fmt(value: float | None, unit: str) -> str:
    if value is None:
        return "?"
    return f"{value:,.0f} pts" if unit == "pts" else f"${value:,.0f}"


def lowest(alert: Alert, found: list[Deal]) -> float | None:
    """Lowest price among everything the search returned (before the alert's own budget filter)."""
    if alert.kind == "award":
        vals = [d.price_points for d in found if d.kind == "award" and d.price_points]
    else:
        vals = [d.price_cash for d in found if d.kind == "cash" and d.price_cash]
    return float(min(vals)) if vals else None


# ---- storage ----------------------------------------------------------------------------------

def record(alert: Alert, current: float | None, insights: list[tuple[str, dict]] | None = None):
    with db.conn() as c:
        if current is not None:
            c.execute("INSERT INTO price_history(alert_id, observed_at, value, unit) VALUES(?,?,?,?)",
                      (alert.id, db.now(), current, unit_for(alert)))
        for day, data in insights or []:
            c.execute("INSERT OR REPLACE INTO price_insights(alert_id, day, data, fetched_at) VALUES(?,?,?,?)",
                      (alert.id, day, json.dumps(data), db.now()))


def history(alert_id: int, days: int = 120) -> list[tuple[str, float]]:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    with db.conn() as c:
        return [(r["observed_at"], r["value"]) for r in c.execute(
            "SELECT observed_at, value FROM price_history WHERE alert_id=? AND observed_at>=? ORDER BY observed_at",
            (alert_id, since))]


def insights_for(alert_id: int) -> dict | None:
    with db.conn() as c:
        row = c.execute("SELECT data FROM price_insights WHERE alert_id=? ORDER BY day LIMIT 1", (alert_id,)).fetchone()
    return json.loads(row["data"]) if row else None


def news_query(alert: Alert) -> str:
    from .providers.serpapi import CITY
    from . import airports
    code = alert.destination.split(",")[0].strip().upper()
    city = CITY.get(code) or airports.CITY_OF.get(code) or code
    return f'"{city}" (flights OR airfare OR airline)'


# ---- the guess itself (pure, easy to test) ------------------------------------------------------

def analyze(alert: Alert, current: float | None, hist: list[tuple[str, float]], insights: dict | None,
            news: list[dict], today: date | None = None) -> dict | None:
    today = today or date.today()
    unit = unit_for(alert)
    if current is None:
        return None
    travel = date.fromisoformat(alert.start_date)
    latest = travel - timedelta(days=MIN_LEAD_DAYS)
    if latest <= today + timedelta(days=7):
        return None
    score, reasons, targets, ends = 0, [], [], []
    price_signal = None  # target from real price data; seasons and news alone never make a guess

    # 1. Google Flights: is today's price above the usual range?
    if unit == "usd" and insights and insights.get("typical_price_range"):
        lo, hi = insights["typical_price_range"][:2]
        if current > hi * 1.05 or (insights.get("price_level") == "high" and current > hi):
            score += 2
            price_signal = float(hi)
            targets.append(float(hi))
            ends.append(today + timedelta(days=45))
            reasons.append(f"Google Flights says {fmt(current, unit)} is higher than usual for this route "
                           f"(it's usually {fmt(lo, unit)} to {fmt(hi, unit)}).")
            ph = [p for p in insights.get("price_history") or [] if isinstance(p, (list, tuple)) and len(p) == 2]
            if ph:
                ts, low = min(ph, key=lambda p: p[1])
                if low <= hi:
                    score += 1
                    reasons.append(f"It was {fmt(low, unit)} on {_md(date.fromtimestamp(ts))} in Google's recent history.")

    # 2. What we've seen ourselves while watching
    if len(hist) >= 5:
        first = datetime.strptime(hist[0][0], "%Y-%m-%d %H:%M:%S").date()
        if (today - first).days >= 10:
            at, low = min(hist, key=lambda h: h[1])
            if current >= low * 1.12:
                score += 1
                price_signal = price_signal or float(round(low * 1.05))
                targets.append(round(low * 1.05))
                ends.append(today + timedelta(days=30))
                reasons.append(f"While watching, we've seen it as low as {fmt(low, unit)} "
                               f"(on {_md(datetime.strptime(at, '%Y-%m-%d %H:%M:%S').date())}).")

    # 3. Yearly sale seasons (cash fares only; award pricing doesn't follow these)
    if unit == "usd":
        for name, (m0, d0), (m1, d1) in SALE_SEASONS:
            for yr in (today.year, today.year + 1):
                start, end = date(yr, m0, d0), date(yr, m1, d1)
                if today <= end and start <= today + timedelta(days=75) and end < latest:
                    score += 1
                    targets.append(round(current * 0.9))
                    ends.append(end + timedelta(days=7))
                    reasons.append(f"Airlines often run {name} around {_md(start)} to {_md(end)}, "
                                   f"and your trip is far enough away to benefit.")
                    break
            else:
                continue
            break

    # 4. News nudges the score; it never makes a prediction on its own
    recent = [n for n in news if n.get("published", "") >= (today - timedelta(days=30)).isoformat()]
    down = [n for n in recent if n.get("signal") == -1]
    up = [n for n in recent if n.get("signal") == 1]
    picked = []
    if len(down) >= 2 and len(down) > len(up):
        score += 1
        picked = down[:3]
        reasons.append(f"{len(down)} recent news stories mention sales, deals or new flights for this destination.")
    elif len(up) >= 2 and len(up) > len(down):
        score -= 1
        picked = up[:3]
        reasons.append(f"Heads up: {len(up)} recent stories point the other way (fuel costs, strikes or cuts).")

    if score < 2 or price_signal is None or price_signal >= current:
        return None
    target = price_signal  # aim for what the price data shows, not a generic season discount
    window_end = min(max(min(ends), today + timedelta(days=14)), latest, today + timedelta(days=MAX_WINDOW_DAYS))
    return {"unit": unit, "baseline": current, "target": float(target), "window_end": window_end.isoformat(),
            "confidence": "medium" if score >= 3 else "low", "reasons": reasons,
            "news": [{k: n.get(k) for k in ("title", "link", "source", "published")} for n in picked],
            "headline": f"Could drop to about {fmt(target, unit)} by {_md(window_end)}"}


def _md(d: date) -> str:
    return f"{d.strftime('%b')} {d.day}"


# ---- lifecycle ---------------------------------------------------------------------------------

def update(alert: Alert, current: float | None, insights: list[tuple[str, dict]] | None = None,
           today: date | None = None) -> dict | None:
    """Called after every check. Returns a newly made prediction (to email about), if any."""
    today = today or date.today()
    record(alert, current, insights)
    unit = unit_for(alert)
    with db.conn() as c:
        for p in c.execute("SELECT * FROM predictions WHERE alert_id=? AND status='open'", (alert.id,)).fetchall():
            best, best_at = p["best_seen"], p["best_seen_at"]
            if current is not None and (best is None or current < best):
                best, best_at = current, db.now()
            if best is not None and best <= p["target"]:
                c.execute("UPDATE predictions SET status='hit', resolved_at=?, best_seen=?, best_seen_at=? WHERE id=?",
                          (db.now(), best, best_at, p["id"]))
            elif today > date.fromisoformat(p["window_end"]):
                c.execute("UPDATE predictions SET status='missed', resolved_at=?, best_seen=?, best_seen_at=? WHERE id=?",
                          (db.now(), best, best_at, p["id"]))
            else:
                c.execute("UPDATE predictions SET best_seen=?, best_seen_at=? WHERE id=?", (best, best_at, p["id"]))
        if c.execute("SELECT 1 FROM predictions WHERE alert_id=? AND (status='open' OR resolved_at>=?)",
                     (alert.id, (datetime.now(timezone.utc) - timedelta(days=COOLDOWN_DAYS)).strftime("%Y-%m-%d %H:%M:%S"))
                     ).fetchone():
            return None
    from . import news as news_mod
    guess = analyze(alert, current, history(alert.id), insights_for(alert.id) if unit == "usd" else None,
                    news_mod.headlines(news_query(alert)), today)
    if not guess:
        return None
    with db.conn() as c:
        guess["id"] = c.execute(
            """INSERT INTO predictions(alert_id, created_at, window_end, unit, baseline, target, best_seen, best_seen_at,
                                       confidence, headline, reasons, news) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (alert.id, db.now(), guess["window_end"], guess["unit"], guess["baseline"], guess["target"], current,
             db.now(), guess["confidence"], guess["headline"], json.dumps(guess["reasons"]), json.dumps(guess["news"]))
        ).lastrowid
    return guess


def _row(r) -> dict:
    p = dict(r)
    p["reasons"] = json.loads(p["reasons"] or "[]")
    p["news"] = json.loads(p["news"] or "[]")
    if p["resolved_at"]:
        p["retires_on"] = (datetime.strptime(p["resolved_at"], "%Y-%m-%d %H:%M:%S").date()
                           + timedelta(days=config.PREDICTION_KEEP_DAYS)).isoformat()
    return p


def visible(alert_ids: list[int]) -> list[dict]:
    """Open predictions, plus finished ones for PREDICTION_KEEP_DAYS so people see how they turned out."""
    if not alert_ids:
        return []
    cutoff = (datetime.now(timezone.utc) - timedelta(days=config.PREDICTION_KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    marks = ",".join("?" * len(alert_ids))
    with db.conn() as c:
        rows = c.execute(f"""SELECT * FROM predictions WHERE alert_id IN ({marks})
                             AND (status='open' OR resolved_at>=?) ORDER BY status='open' DESC, id DESC""",
                         (*alert_ids, cutoff)).fetchall()
    return [_row(r) for r in rows]
