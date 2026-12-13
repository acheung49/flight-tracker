"""Recent travel headlines from Google News RSS (free, no key). Fetched at most once a day per
search and cached in the database, so it costs nothing against SerpApi or seats.aero limits."""
from __future__ import annotations
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus
import httpx
from . import config, db

RSS = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"

# Plain keyword signals. Crude on purpose: it only nudges a prediction, never makes one alone.
CHEAPER = ["fare sale", "flight sale", "sale", "deal", "cheap", "discount", "promo", "bargain", "lower fares",
           "fares fall", "fares drop", "price drop", "fare war", "new route", "new service", "launches", "launch",
           "adds flights", "more flights", "new nonstop", "nonstop service", "resumes", "increase capacity"]
PRICIER = ["surcharge", "fuel price", "fuel cost", "price hike", "fares rise", "fares soar", "higher fares",
           "strike", "cuts flights", "suspend", "suspends", "cancels", "cancelled", "shortage", "record demand",
           "sold out", "grounded", "visa rule", "tariff"]


def signal(title: str) -> int:
    t = title.lower()
    down = any(re.search(r"\b" + re.escape(k) + r"\b", t) for k in CHEAPER)
    up = any(re.search(r"\b" + re.escape(k) + r"\b", t) for k in PRICIER)
    return -1 if down and not up else 1 if up and not down else 0  # -1 = prices may fall


def parse(xml: str) -> list[dict]:
    items = []
    for it in ET.fromstring(xml).iter("item"):
        title = (it.findtext("title") or "").strip()
        try:
            pub = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(timezone.utc).strftime("%Y-%m-%d")
        except (TypeError, ValueError):
            pub = ""
        src = it.find("source")
        items.append({"title": title, "link": it.findtext("link") or "", "published": pub,
                      "source": src.text if src is not None else "", "signal": signal(title)})
    return items


def fetch(query: str) -> list[dict]:
    r = httpx.get(RSS.format(q=quote_plus(query + " when:30d")), timeout=20, follow_redirects=True,
                  headers={"User-Agent": "flight-tracker/1.0"})
    r.raise_for_status()
    return parse(r.text)


def headlines(query: str, max_age_hours: float = 24) -> list[dict]:
    if not config.PREDICTION_NEWS:
        return []
    with db.conn() as c:
        row = c.execute("SELECT fetched_at, data FROM news_cache WHERE query=?", (query,)).fetchone()
    if row and datetime.strptime(row["fetched_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc) \
            > datetime.now(timezone.utc) - timedelta(hours=max_age_hours):
        return json.loads(row["data"])
    try:
        items = fetch(query)
    except Exception as e:  # news is optional; keep the old copy if the fetch fails
        print("news fetch failed:", e)
        return json.loads(row["data"]) if row else []
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO news_cache(query, fetched_at, data) VALUES(?,?,?)",
                  (query, db.now(), json.dumps(items[:30])))
    return items[:30]
