"""Monthly search budgets per paid source, counted in the database (resets each calendar month)."""
from __future__ import annotations
from datetime import date
from . import config, db

LIMITS = {"serpapi": lambda: config.SERPAPI_MONTHLY, "searchapi": lambda: config.SEARCHAPI_MONTHLY,
          "duffel": lambda: config.DUFFEL_MONTHLY}


def month() -> str:
    return date.today().strftime("%Y-%m")


def used(provider: str) -> int:
    with db.conn() as c:
        row = c.execute("SELECT count FROM api_usage WHERE provider=? AND month=?", (provider, month())).fetchone()
    return row["count"] if row else 0


def remaining(provider: str) -> int:
    return max(0, int(LIMITS[provider]()) - used(provider))


def spend(provider: str, n: int = 1):
    with db.conn() as c:
        c.execute("""INSERT INTO api_usage(provider, month, count) VALUES(?,?,?)
                     ON CONFLICT(provider, month) DO UPDATE SET count=count+excluded.count""", (provider, month(), n))


def summary() -> list[dict]:
    keys = {"serpapi": config.SERPAPI_API_KEY, "searchapi": config.SEARCHAPI_API_KEY, "duffel": config.DUFFEL_ACCESS_TOKEN}
    names = {"serpapi": "SerpApi (Google Flights + hotels)", "searchapi": "SearchApi (Google Flights)", "duffel": "Duffel (airline fares)"}
    rows = [{"name": names[p], "used": used(p), "limit": int(LIMITS[p]()), "on": bool(keys[p])} for p in LIMITS]
    rows.append({"name": "Travelpayouts (cached prices, free)", "used": "free", "limit": "no monthly limit",
                 "on": bool(config.TRAVELPAYOUTS_TOKEN)})
    return rows
