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
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT, is_admin INTEGER DEFAULT 0, created_at TEXT, last_login TEXT);
CREATE TABLE IF NOT EXISTS email_prefs (email TEXT PRIMARY KEY, deal_emails INTEGER DEFAULT 0, updated_at TEXT);
CREATE TABLE IF NOT EXISTS invites (email TEXT PRIMARY KEY, invited_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS trip_groups (id INTEGER PRIMARY KEY, name TEXT NOT NULL, owner_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS group_members (
  group_id INTEGER, email TEXT, added_by INTEGER, added_at TEXT, PRIMARY KEY (group_id, email));
CREATE TABLE IF NOT EXISTS price_history (id INTEGER PRIMARY KEY, alert_id INTEGER, observed_at TEXT, value REAL, unit TEXT);
CREATE TABLE IF NOT EXISTS price_insights (alert_id INTEGER, day TEXT, data TEXT, fetched_at TEXT, PRIMARY KEY (alert_id, day));
CREATE TABLE IF NOT EXISTS route_prices (route TEXT, observed_on TEXT, travel_date TEXT, value REAL);
CREATE INDEX IF NOT EXISTS route_prices_route ON route_prices(route, travel_date);
CREATE TABLE IF NOT EXISTS api_usage (provider TEXT, month TEXT, count INTEGER DEFAULT 0, PRIMARY KEY (provider, month));
CREATE TABLE IF NOT EXISTS group_keys (key TEXT PRIMARY KEY, group_id INTEGER, created_by INTEGER, created_at TEXT, revoked_at TEXT);
CREATE TABLE IF NOT EXISTS discord_links (channel_id TEXT PRIMARY KEY, group_id INTEGER, channel_name TEXT, linked_at TEXT, key TEXT);
CREATE TABLE IF NOT EXISTS itineraries (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, group_id INTEGER, data TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
  updated_by INTEGER, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS news_cache (query TEXT PRIMARY KEY, fetched_at TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS predictions (
  id INTEGER PRIMARY KEY, alert_id INTEGER, created_at TEXT, window_end TEXT, unit TEXT, baseline REAL, target REAL,
  best_seen REAL, best_seen_at TEXT, confidence TEXT, headline TEXT, reasons TEXT, news TEXT,
  status TEXT DEFAULT 'open', resolved_at TEXT, notified INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS login_tokens (token_hash TEXT PRIMARY KEY, email TEXT, expires_at TEXT, used INTEGER DEFAULT 0);
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")  # UTC, sortable, matches SQLite datetime()


_ready = set()


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    if config.DB_PATH not in _ready:
        c.executescript(SCHEMA)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(alerts)")}
        if "user_id" not in cols:  # upgrade a database from the single-user version
            c.execute("ALTER TABLE alerts ADD COLUMN user_id INTEGER")
        if "group_id" not in cols:
            c.execute("ALTER TABLE alerts ADD COLUMN group_id INTEGER")
        if "last_serpapi" not in cols:
            c.execute("ALTER TABLE alerts ADD COLUMN last_serpapi TEXT")
        tcols = {r["name"] for r in c.execute("PRAGMA table_info(login_tokens)")}
        if "code_hash" not in tcols:
            c.execute("ALTER TABLE login_tokens ADD COLUMN code_hash TEXT")
            c.execute("ALTER TABLE login_tokens ADD COLUMN attempts INTEGER DEFAULT 0")
        cols = {r["name"] for r in c.execute("PRAGMA table_info(approvals)")}
        if "user_id" not in cols:
            c.execute("ALTER TABLE approvals ADD COLUMN user_id INTEGER")
        cols = {r["name"] for r in c.execute("PRAGMA table_info(email_prefs)")}
        for col in ("alt_email", "alt_pending", "alt_token", "alt_expires", "alt_sent_at"):
            if col not in cols:
                c.execute(f"ALTER TABLE email_prefs ADD COLUMN {col} TEXT")
        c.commit()
        _ready.add(config.DB_PATH)
    return c


def _alert(row) -> Alert:
    data = json.loads(row["data"])
    names = {f.name for f in fields(Alert)}
    a = Alert(**{k: v for k, v in data.items() if k in names})
    a.id = row["id"]
    a.user_id = row["user_id"]
    a.group_id = row["group_id"] if "group_id" in row.keys() else None
    return a


def _deal(data: str) -> Deal:
    d = json.loads(data)
    d["segments"] = [Segment(**s) for s in d.get("segments", [])]
    return Deal(**d)


def save_alert(a: Alert) -> int:
    with conn() as c:
        data = json.dumps({k: v for k, v in a.as_dict().items() if k not in ("id", "user_id", "group_id")})
        if a.id:
            c.execute("UPDATE alerts SET data=?, group_id=? WHERE id=?", (data, a.group_id, a.id))
            return a.id
        return c.execute("INSERT INTO alerts(data, created_at, user_id, group_id) VALUES(?,?,?,?)",
                         (data, now(), a.user_id, a.group_id)).lastrowid


def get_alert(alert_id: int) -> Alert | None:
    with conn() as c:
        row = c.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
        return _alert(row) if row else None


def list_alerts(user_id: int | None = None) -> list[tuple[Alert, str | None]]:
    """All alerts (for the background checker) or one person's alerts."""
    with conn() as c:
        if user_id is None:
            rows = c.execute("SELECT * FROM alerts ORDER BY id DESC")
        else:  # their own alerts plus alerts shared with any trip group they're in
            rows = c.execute("""SELECT * FROM alerts WHERE user_id=? OR group_id IN (
                                  SELECT gm.group_id FROM group_members gm JOIN users u ON u.email=gm.email WHERE u.id=?)
                                ORDER BY id DESC""", (user_id, user_id))
        return [(_alert(r), r["last_checked"]) for r in rows]


def delete_alert(alert_id: int):
    with conn() as c:
        c.execute("DELETE FROM alerts WHERE id=?", (alert_id,))
        for t in ("price_history", "price_insights", "predictions"):
            c.execute(f"DELETE FROM {t} WHERE alert_id=?", (alert_id,))
        c.execute("DELETE FROM deals WHERE alert_id=?", (alert_id,))


def serpapi_due(alert_id: int, hours: float) -> bool:
    with conn() as c:
        row = c.execute("SELECT last_serpapi FROM alerts WHERE id=?", (alert_id,)).fetchone()
        if not row or not row["last_serpapi"]:
            return True
        return c.execute("SELECT ? <= datetime('now', ?)", (row["last_serpapi"], f"-{int(hours * 60)} minutes")).fetchone()[0] == 1


def mark_serpapi(alert_id: int):
    with conn() as c:
        c.execute("UPDATE alerts SET last_serpapi=? WHERE id=?", (now(), alert_id))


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


def deals_for(alert_id: int, fresh_hours: int = 50) -> list[tuple[int, Deal, str]]:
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


def record_approval(deal_id: int, status: str, note: str = "", user_id: int | None = None):
    with conn() as c:
        c.execute("INSERT INTO approvals(deal_id, status, created_at, note, user_id) VALUES(?,?,?,?,?)",
                  (deal_id, status, now(), note, user_id))


def approvals(user_id: int) -> list[sqlite3.Row]:
    with conn() as c:
        return c.execute("SELECT * FROM approvals WHERE user_id=? ORDER BY id DESC LIMIT 50", (user_id,)).fetchall()


# ---- people -------------------------------------------------------------

def get_user(user_id: int):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def user_by_email(email: str):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE email=?", (email.lower().strip(),)).fetchone()


def upsert_user(email: str, name: str = "", is_admin: bool = False) -> int:
    email = email.lower().strip()
    with conn() as c:
        row = c.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if row:
            c.execute("UPDATE users SET last_login=?, name=COALESCE(NULLIF(?, ''), name), is_admin=MAX(is_admin, ?) WHERE id=?",
                      (now(), name, int(is_admin), row["id"]))
            return row["id"]
        return c.execute("INSERT INTO users(email, name, is_admin, created_at, last_login) VALUES(?,?,?,?,?)",
                         (email, name, int(is_admin), now(), now())).lastrowid


def list_users():
    with conn() as c:
        return c.execute("SELECT u.*, (SELECT COUNT(*) FROM alerts a WHERE a.user_id=u.id) AS alert_count "
                         "FROM users u ORDER BY u.id").fetchall()


def add_invite(email: str, invited_by: int | None):
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO invites(email, invited_by, created_at) VALUES(?,?,?)",
                  (email.lower().strip(), invited_by, now()))


def remove_invite(email: str):
    with conn() as c:
        c.execute("DELETE FROM invites WHERE email=?", (email.lower().strip(),))


def list_invites():
    with conn() as c:
        return c.execute("SELECT * FROM invites ORDER BY created_at DESC").fetchall()


def is_invited(email: str) -> bool:
    with conn() as c:
        return c.execute("SELECT 1 FROM invites WHERE email=?", (email.lower().strip(),)).fetchone() is not None


def save_login_token(token_hash: str, email: str, expires_at: str, code_hash: str = ""):
    with conn() as c:
        c.execute("DELETE FROM login_tokens WHERE expires_at < ?", (now(),))
        c.execute("INSERT INTO login_tokens(token_hash, email, expires_at, code_hash) VALUES(?,?,?,?)",
                  (token_hash, email, expires_at, code_hash))


def use_login_code(email: str, code_hash: str, max_attempts: int = 5) -> bool:
    """Check the 6-digit code for the newest unused link. Each wrong guess counts; after
    max_attempts the code stops working and a new email is needed."""
    with conn() as c:
        row = c.execute("SELECT * FROM login_tokens WHERE email=? AND used=0 AND expires_at > ? "
                        "ORDER BY expires_at DESC LIMIT 1", (email, now())).fetchone()
        if not row or not row["code_hash"] or (row["attempts"] or 0) >= max_attempts:
            return False
        if row["code_hash"] != code_hash:
            c.execute("UPDATE login_tokens SET attempts=COALESCE(attempts,0)+1 WHERE token_hash=?", (row["token_hash"],))
            return False
        c.execute("UPDATE login_tokens SET used=1 WHERE token_hash=?", (row["token_hash"],))
        return True


def recent_login_token(email: str, since: str) -> bool:
    with conn() as c:
        return c.execute("SELECT 1 FROM login_tokens WHERE email=? AND used=0 AND expires_at > ?", (email, since)).fetchone() is not None


def use_login_token(token_hash: str) -> str | None:
    """Return the email for a valid, unused, unexpired token and burn it."""
    with conn() as c:
        row = c.execute("SELECT * FROM login_tokens WHERE token_hash=? AND used=0 AND expires_at > ?",
                        (token_hash, now())).fetchone()
        if not row:
            return None
        c.execute("UPDATE login_tokens SET used=1 WHERE token_hash=?", (token_hash,))
        return row["email"]


# ---- trip groups ----------------------------------------------------------

def create_group(name: str, owner_id: int, owner_email: str) -> int:
    with conn() as c:
        gid = c.execute("INSERT INTO trip_groups(name, owner_id, created_at) VALUES(?,?,?)",
                        (name.strip() or "Trip group", owner_id, now())).lastrowid
        c.execute("INSERT OR IGNORE INTO group_members(group_id, email, added_by, added_at) VALUES(?,?,?,?)",
                  (gid, owner_email.lower(), owner_id, now()))
        return gid


def get_group(group_id: int):
    with conn() as c:
        return c.execute("SELECT * FROM trip_groups WHERE id=?", (group_id,)).fetchone()


def rename_group(group_id: int, name: str):
    with conn() as c:
        c.execute("UPDATE trip_groups SET name=? WHERE id=?", (name.strip() or "Trip group", group_id))


def active_key(group_id: int):
    with conn() as c:
        return c.execute("SELECT * FROM group_keys WHERE group_id=? AND revoked_at IS NULL ORDER BY created_at DESC",
                         (group_id,)).fetchone()


def make_key(group_id: int, key: str, user_id: int):
    with conn() as c:
        c.execute("UPDATE group_keys SET revoked_at=? WHERE group_id=? AND revoked_at IS NULL", (now(), group_id))
        c.execute("INSERT INTO group_keys(key, group_id, created_by, created_at) VALUES(?,?,?,?)", (key, group_id, user_id, now()))


def revoke_key(group_id: int):
    """Revoking also disconnects every channel linked to the group."""
    with conn() as c:
        c.execute("UPDATE group_keys SET revoked_at=? WHERE group_id=? AND revoked_at IS NULL", (now(), group_id))
        c.execute("DELETE FROM discord_links WHERE group_id=?", (group_id,))


def delete_group(group_id: int):
    """Shared alerts and trip plans become their creator's own again."""
    with conn() as c:
        c.execute("UPDATE alerts SET group_id=NULL WHERE group_id=?", (group_id,))
        c.execute("UPDATE itineraries SET group_id=NULL, version=version+1 WHERE group_id=?", (group_id,))
        c.execute("DELETE FROM group_members WHERE group_id=?", (group_id,))
        c.execute("UPDATE group_keys SET revoked_at=? WHERE group_id=? AND revoked_at IS NULL", (now(), group_id))
        c.execute("DELETE FROM discord_links WHERE group_id=?", (group_id,))
        c.execute("DELETE FROM trip_groups WHERE id=?", (group_id,))


def groups_for(email: str):
    with conn() as c:
        return c.execute("""SELECT g.*, (SELECT COUNT(*) FROM group_members m WHERE m.group_id=g.id) AS member_count,
                                   (SELECT COUNT(*) FROM alerts a WHERE a.group_id=g.id) AS alert_count
                            FROM trip_groups g JOIN group_members gm ON gm.group_id=g.id
                            WHERE gm.email=? ORDER BY g.id DESC""", (email.lower(),)).fetchall()


def group_members(group_id: int):
    """Members with their account details if they've signed in already."""
    with conn() as c:
        return c.execute("""SELECT gm.email, gm.added_at, u.id AS user_id, u.name, u.last_login
                            FROM group_members gm LEFT JOIN users u ON u.email=gm.email
                            WHERE gm.group_id=? ORDER BY gm.added_at""", (group_id,)).fetchall()


def is_group_member(group_id: int, email: str) -> bool:
    with conn() as c:
        return c.execute("SELECT 1 FROM group_members WHERE group_id=? AND email=?",
                         (group_id, email.lower())).fetchone() is not None


def add_group_member(group_id: int, email: str, added_by: int) -> bool:
    with conn() as c:
        cur = c.execute("INSERT OR IGNORE INTO group_members(group_id, email, added_by, added_at) VALUES(?,?,?,?)",
                        (group_id, email.lower().strip(), added_by, now()))
        return cur.rowcount == 1


def remove_group_member(group_id: int, email: str):
    with conn() as c:
        c.execute("DELETE FROM group_members WHERE group_id=? AND email=?", (group_id, email.lower()))


def group_emails(group_id: int) -> list[str]:
    with conn() as c:
        return [r["email"] for r in c.execute("SELECT email FROM group_members WHERE group_id=?", (group_id,))]


def wants_deal_emails(email: str) -> bool:
    """Deal and prediction emails are opt-in per person (off until they turn them on)."""
    with conn() as c:
        row = c.execute("SELECT deal_emails FROM email_prefs WHERE email=?", ((email or "").lower(),)).fetchone()
    return bool(row and row["deal_emails"])


def set_deal_emails(email: str, on: bool):
    with conn() as c:
        c.execute("""INSERT INTO email_prefs(email, deal_emails, updated_at) VALUES(?,?,?)
                     ON CONFLICT(email) DO UPDATE SET deal_emails=excluded.deal_emails, updated_at=excluded.updated_at""",
                  ((email or "").lower(), 1 if on else 0, now()))


def opted_in(emails: list[str]) -> list[str]:
    """Approved emails of people who turned deal emails on."""
    return [e for e in emails if e and wants_deal_emails(e)]


def email_prefs(email: str) -> dict:
    with conn() as c:
        row = c.execute("SELECT * FROM email_prefs WHERE email=?", ((email or "").lower(),)).fetchone()
    return dict(row) if row else {"email": (email or "").lower(), "deal_emails": 0}


def deal_recipients(emails: list[str]) -> list[str]:
    """Where deal emails actually go: each opted-in person's confirmed other address, else their approved one."""
    out = []
    for e in opted_in(emails):
        addr = email_prefs(e).get("alt_email") or e
        if addr not in out:
            out.append(addr)
    return out


def _ensure_prefs(c, email: str):
    c.execute("INSERT OR IGNORE INTO email_prefs(email, deal_emails, updated_at) VALUES(?,0,?)", (email, now()))


def start_alt_email(email: str, alt: str, token_hash: str, expires: str):
    with conn() as c:
        _ensure_prefs(c, email.lower())
        c.execute("UPDATE email_prefs SET alt_pending=?, alt_token=?, alt_expires=?, alt_sent_at=? WHERE email=?",
                  (alt.lower(), token_hash, expires, now(), email.lower()))


def confirm_alt_email(token_hash: str) -> str | None:
    """Make the pending address the delivery address. Returns it, or None if the link is wrong or expired."""
    with conn() as c:
        row = c.execute("SELECT * FROM email_prefs WHERE alt_token=? AND alt_expires>=?", (token_hash, now())).fetchone()
        if not row or not row["alt_pending"]:
            return None
        c.execute("UPDATE email_prefs SET alt_email=alt_pending, alt_pending=NULL, alt_token=NULL, alt_expires=NULL, "
                  "updated_at=? WHERE email=?", (now(), row["email"]))
        return row["alt_pending"]


def clear_alt_email(email: str):
    with conn() as c:
        c.execute("UPDATE email_prefs SET alt_email=NULL, alt_pending=NULL, alt_token=NULL, alt_expires=NULL WHERE email=?",
                  (email.lower(),))


def approvals_for_deal(deal_id: int):
    with conn() as c:
        # latest choice per person
        return c.execute("""SELECT a.*, u.name, u.email FROM approvals a LEFT JOIN users u ON u.id=a.user_id
                            WHERE a.id IN (SELECT MAX(id) FROM approvals WHERE deal_id=? GROUP BY user_id)
                            ORDER BY a.id""", (deal_id,)).fetchall()


def get_setting(key: str) -> str | None:
    with conn() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None


def set_setting(key: str, value: str):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", (key, value))


# ---- trip plans ---------------------------------------------------------------

_ITINERARY = """SELECT i.*, g.name AS group_name, g.owner_id AS group_owner, o.name AS owner_name, o.email AS owner_email,
                       w.name AS by_name, w.email AS by_email
                FROM itineraries i LEFT JOIN trip_groups g ON g.id=i.group_id
                LEFT JOIN users o ON o.id=i.user_id LEFT JOIN users w ON w.id=i.updated_by"""
_CAN_SEE = "(i.user_id=? OR i.group_id IN (SELECT group_id FROM group_members WHERE email=?))"


def itineraries_for(user) -> list[sqlite3.Row]:
    """Trip plans this person made, plus the ones shared with a group they're in."""
    with conn() as c:
        return c.execute(f"{_ITINERARY} WHERE {_CAN_SEE} ORDER BY i.id", (user["id"], user["email"].lower())).fetchall()


def itinerary_versions(user) -> dict[str, int]:
    with conn() as c:
        return {str(r["id"]): r["version"] for r in c.execute(
            f"SELECT i.id, i.version FROM itineraries i WHERE {_CAN_SEE}", (user["id"], user["email"].lower()))}


def get_itinerary(itinerary_id: int, user):
    """None when it doesn't exist or this person may not see it."""
    with conn() as c:
        return c.execute(f"{_ITINERARY} WHERE i.id=? AND {_CAN_SEE}",
                         (itinerary_id, user["id"], user["email"].lower())).fetchone()


def group_itineraries(group_id: int) -> list[sqlite3.Row]:
    with conn() as c:
        return c.execute(f"{_ITINERARY} WHERE i.group_id=? ORDER BY i.id DESC", (group_id,)).fetchall()


def add_itinerary(user_id: int, data: dict, group_id: int | None) -> int:
    with conn() as c:
        return c.execute("""INSERT INTO itineraries (user_id, group_id, data, updated_by, created_at, updated_at)
                            VALUES (?,?,?,?,?,?)""", (user_id, group_id, json.dumps(data), user_id, now(), now())).lastrowid


def save_itinerary(itinerary_id: int, data: dict, version: int, user_id: int) -> bool:
    """False when someone else saved first, so their change is never overwritten."""
    with conn() as c:
        return c.execute("""UPDATE itineraries SET data=?, version=version+1, updated_by=?, updated_at=?
                            WHERE id=? AND version=?""", (json.dumps(data), user_id, now(), itinerary_id, version)).rowcount == 1


def share_itinerary(itinerary_id: int, group_id: int | None):
    with conn() as c:
        c.execute("UPDATE itineraries SET group_id=?, version=version+1 WHERE id=?", (group_id, itinerary_id))


def delete_itinerary(itinerary_id: int):
    with conn() as c:
        c.execute("DELETE FROM itineraries WHERE id=?", (itinerary_id,))
