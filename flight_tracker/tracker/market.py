"""Outside data for price predictions. All free, no keys, cached in the database.

- Jet fuel and Brent crude prices from FRED (St. Louis Fed), daily series DJFUELUSGULF and DCOILBRENTEU.
  Checked at most once a day.
- Past years' average fares from the US DOT Consumer Airfare Report (Table 1, top 1,000 city pairs).
  Covers routes inside the 48 contiguous US states only, by quarter, published about 6 to 9 months late.
  Checked at most once a month per route.

There is no free source of past international fares, so for routes like SFO to Shanghai the tracker
builds its own history as it runs (see predict.py, "same time last year")."""
from __future__ import annotations
import csv
import io
import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
import httpx
from . import airports, config, db

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}&cosd={start}"
DOT = "https://data.transportation.gov/resource/4f3n-jbg2.json"
QUARTER_NAMES = {1: "January to March", 2: "April to June", 3: "July to September", 4: "October to December"}


def _cached(key: str, max_age_hours: float, fetch):
    with db.conn() as c:
        row = c.execute("SELECT fetched_at, data FROM news_cache WHERE query=?", (key,)).fetchone()
    if row and datetime.strptime(row["fetched_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc) \
            > datetime.now(timezone.utc) - timedelta(hours=max_age_hours):
        return json.loads(row["data"])
    try:
        data = fetch()
    except Exception as e:  # outside data is optional; keep the old copy if a fetch fails
        print(f"{key} fetch failed:", e)
        return json.loads(row["data"]) if row else None
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO news_cache(query, fetched_at, data) VALUES(?,?,?)", (key, db.now(), json.dumps(data)))
    return data


# ---- fuel ---------------------------------------------------------------------------------------

def parse_fred(text: str) -> list[tuple[str, float]]:
    rows = list(csv.reader(io.StringIO(text)))
    out = []
    for r in rows[1:]:
        if len(r) >= 2 and r[1] not in ("", "."):
            try:
                out.append((r[0], float(r[1])))
            except ValueError:
                pass
    return out


def trend(series: list[tuple[str, float]]) -> dict | None:
    """Latest value and % change vs. about three months earlier (10-day averages to smooth noise)."""
    if len(series) < 40:
        return None
    last = series[-1]
    recent = [v for _, v in series[-10:]]
    then_end = date.fromisoformat(last[0]) - timedelta(days=90)
    earlier = [v for d, v in series if then_end - timedelta(days=14) <= date.fromisoformat(d) <= then_end]
    if not earlier:
        return None
    a, b = sum(recent) / len(recent), sum(earlier) / len(earlier)
    return {"latest": last[1], "as_of": last[0], "change_pct": round(100 * (a - b) / b, 1)}


def fuel() -> dict | None:
    if not config.PREDICTION_MARKET_DATA:
        return None
    start = (date.today() - timedelta(days=200)).isoformat()

    def get(series_id):
        r = httpx.get(FRED.format(id=series_id, start=start), timeout=20, follow_redirects=True)
        r.raise_for_status()
        return parse_fred(r.text)
    jet = _cached("fred:DJFUELUSGULF", 24, lambda: get("DJFUELUSGULF"))
    brent = _cached("fred:DCOILBRENTEU", 24, lambda: get("DCOILBRENTEU"))
    out = {"jet": trend(jet) if jet else None, "brent": trend(brent) if brent else None}
    return out if out["jet"] or out["brent"] else None


# ---- past years' US fares (DOT) -----------------------------------------------------------------

def _us_city(codes: str) -> list[str]:
    names = []
    for code in codes.split(","):
        a = airports.BY_CODE.get(code.strip().upper())
        if a and a[2] == "USA":
            name = a[1]
            for suffix in (" Love Field", " Midway", " Hobby"):
                name = name.replace(suffix, "")
            if name not in names:
                names.append(name)
    return names


def dot_history(origin: str, destination: str) -> list[dict] | None:
    """Rows of {year, quarter, fare} for this city pair, either direction. None for non-US routes."""
    if not config.PREDICTION_MARKET_DATA:
        return None
    o, d = _us_city(origin), _us_city(destination)
    if not o or not d:
        return None

    def get():
        def like(field, names):
            return "(" + " OR ".join(f"{field} like '%{n.replace(chr(39), '')}%'" for n in names) + ")"
        where = f"({like('city1', o)} AND {like('city2', d)}) OR ({like('city1', d)} AND {like('city2', o)})"
        r = httpx.get(DOT, params={"$select": "year,quarter,fare,passengers", "$where": where,
                                   "$order": "year DESC", "$limit": "400"}, timeout=30)
        r.raise_for_status()
        return [{"year": int(x["year"]), "quarter": int(x["quarter"]), "fare": float(x["fare"]),
                 "passengers": float(x.get("passengers") or 0)} for x in r.json() if x.get("fare")]
    return _cached(f"dot:{','.join(o)}>{','.join(d)}", 24 * 30, get)


def quarter_average(rows: list[dict], quarter: int, years: int = 3) -> dict | None:
    """Passenger-weighted average fare for a travel quarter over the most recent `years` years that have it."""
    q = [r for r in rows if r["quarter"] == quarter]
    if not q:
        return None
    keep = sorted({r["year"] for r in q}, reverse=True)[:years]
    q = [r for r in q if r["year"] in keep]
    w = sum(r["passengers"] or 1 for r in q)
    avg = sum(r["fare"] * (r["passengers"] or 1) for r in q) / w
    return {"fare": round(avg), "years": f"{min(keep)}" if len(keep) == 1 else f"{min(keep)} to {max(keep)}",
            "quarter_name": QUARTER_NAMES[quarter]}
