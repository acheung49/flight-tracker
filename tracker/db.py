from __future__ import annotations
import json
import sqlite3
from dataclasses import fields, asdict
from datetime import datetime, timezone
from . import config
from .models import Alert, Deal, Segment

SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY, data TEXT NOT NULL, created_at TEXT, last_checked TEXT);
CREATE TABLE IF NOT EXISTS deals (
  id INTEGER PRIMARY KEY, alert_id INTEGER, key TEXT, data TEXT, first_seen TEXT, last_seen TEXT,
  notified INTEGER DEFAULT 0, UNIQUE(alert_id, key));
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY, deal_id INTEGER, status TEXT, created_at TEXT, note TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")  # UTC, sortable, matches SQLite datetime()


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def _alert(row) -> Alert:
    data = json.loads(row["data"])
    names = {f.name for f in fields(Alert)}
    a = Alert(**{k: v for k, v in data.items() if k in names})
    a.id = row["id"]
    return a


def _deal(data: str) -> Deal:
    d = json.loads(data)
    d["segments"] = [Segment(**s) for s in d.get("segments", [])]
    return Deal(**d)


def save_alert(a: Alert) -> int:
    with conn() as c:
        data = json.dumps({k: v for k, v in a.as_dict().items() if k != "id"})
        if a.id:
            c.execute("UPDATE alerts SET data=? WHERE id=?", (data, a.id))
            return a.id
        return c.execute("INSERT INTO alerts(data, created_at) VALUES(?,?)", (data, now())).lastrowid


def get_alert(alert_id: int) -> Alert | None:
    with conn() as c:
        row = c.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
        return _alert(row) if row else None


def list_alerts() -> list[tuple[Alert, str | None]]:
    with conn() as c:
        return [(_alert(r), r["last_checked"]) for r in c.execute("SELECT * FROM alerts ORDER BY id DESC")]


def delete_alert(alert_id: int):
    with conn() as c:
        c.execute("DELETE FROM alerts WHERE id=?", (alert_id,))
        c.execute("DELETE FROM deals WHERE alert_id=?", (alert_id,))


def mark_checked(alert_id: int):
    with conn() as c:
        c.execute("UPDATE alerts SET last_checked=? WHERE id=?", (now(), alert_id))


def upsert_deals(alert_id: int, deals: list[Deal]) -> list[tuple[int, Deal]]:
    """Store deals; return (id, deal) for ones not seen before."""
    new = []
    with conn() as c:
        for d in deals:
            data = json.dumps(asdict(d))
            row = c.execute("SELECT id FROM deals WHERE alert_id=? AND key=?", (alert_id, d.key)).fetchone()
            if row:
                c.execute("UPDATE deals SET data=?, last_seen=? WHERE id=?", (data, now(), row["id"]))
            else:
                did = c.execute("INSERT INTO deals(alert_id, key, data, first_seen, last_seen) VALUES(?,?,?,?,?)",
                                (alert_id, d.key, data, now(), now())).lastrowid
                new.append((did, d))
    return new


def mark_notified(ids: list[int]):
    with conn() as c:
        c.executemany("UPDATE deals SET notified=1 WHERE id=?", [(i,) for i in ids])


def deals_for(alert_id: int, fresh_hours: int = 24) -> list[tuple[int, Deal, str]]:
    """Deals seen in the latest checks (stale ones have likely disappeared)."""
    with conn() as c:
        rows = c.execute("SELECT * FROM deals WHERE alert_id=? AND last_seen >= datetime('now', ?) ",
                         (alert_id, f"-{fresh_hours} hours")).fetchall()
        rows = rows or c.execute("SELECT * FROM deals WHERE alert_id=?", (alert_id,)).fetchall()
        return [(r["id"], _deal(r["data"]), r["first_seen"]) for r in rows]


def get_deal(deal_id: int) -> tuple[int, Deal] | None:
    with conn() as c:
        r = c.execute("SELECT * FROM deals WHERE id=?", (deal_id,)).fetchone()
        return (r["alert_id"], _deal(r["data"])) if r else None


def record_approval(deal_id: int, status: str, note: str = ""):
    with conn() as c:
        c.execute("INSERT INTO approvals(deal_id, status, created_at, note) VALUES(?,?,?,?)", (deal_id, status, now(), note))


def approvals() -> list[sqlite3.Row]:
    with conn() as c:
        return c.execute("SELECT * FROM approvals ORDER BY id DESC LIMIT 50").fetchall()
