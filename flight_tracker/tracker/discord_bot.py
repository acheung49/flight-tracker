"""Post a trip group's important deals to Discord channels as the group's bot (clawdbot).

How a channel gets linked:
  1. On the group page, someone makes a group key (FT-...). It's tied to that one group and can be revoked.
  2. They post the key in a Discord channel where clawdbot is. Clawdbot (Claude Code on Alan's PC) sees it
     and calls POST /api/discord/link with the key, the channel id and the bot secret.
  3. From then on the tracker itself posts the group's important new flight deals to that channel through
     Discord's API with the bot's token, so posts keep coming even when the PC is off.
"@clawdbot stop" unlinks the channel. Clawdbot handles it right away through /api/discord/stop, and the
tracker also checks linked channels every few minutes for it, so it works when the PC is off too."""
from __future__ import annotations
import re
import secrets
from datetime import datetime, timezone
import httpx
from . import config, db
from .models import Deal

API = "https://discord.com/api/v10"
KEY_RE = re.compile(r"\bFT-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}\b")
MAX_POSTS = 3  # "important": the cheapest few new flights per check, never hotels or cached prices


def enabled() -> bool:
    return bool(config.DISCORD_BOT_TOKEN)


def _h() -> dict:
    return {"Authorization": f"Bot {config.DISCORD_BOT_TOKEN}"}


# ---- keys and links -----------------------------------------------------------------------------

def new_key() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "FT-" + "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


def bot_secret() -> str:
    """Shared secret clawdbot sends with API calls (shown to admins on the People page)."""
    s = db.get_setting("bot_api_secret")
    if not s:
        s = secrets.token_urlsafe(24)
        db.set_setting("bot_api_secret", s)
    return s


def link(key: str, channel_id: str, channel_name: str = "") -> dict | None:
    """Returns the group, or None if the key is unknown or revoked."""
    with db.conn() as c:
        row = c.execute("SELECT g.* FROM group_keys k JOIN trip_groups g ON g.id=k.group_id "
                        "WHERE k.key=? AND k.revoked_at IS NULL", (key.strip().upper(),)).fetchone()
        if not row:
            return None
        c.execute("INSERT OR REPLACE INTO discord_links(channel_id, group_id, channel_name, linked_at, key) VALUES(?,?,?,?,?)",
                  (channel_id, row["id"], channel_name, db.now(), key.strip().upper()))
        return dict(row)


def unlink(channel_id: str) -> dict | None:
    with db.conn() as c:
        row = c.execute("SELECT l.*, g.name FROM discord_links l JOIN trip_groups g ON g.id=l.group_id WHERE channel_id=?",
                        (channel_id,)).fetchone()
        c.execute("DELETE FROM discord_links WHERE channel_id=?", (channel_id,))
        return dict(row) if row else None


def links_for(group_id: int) -> list:
    with db.conn() as c:
        return c.execute("SELECT * FROM discord_links WHERE group_id=? ORDER BY linked_at", (group_id,)).fetchall()


# ---- posting ------------------------------------------------------------------------------------

def post(channel_id: str, content: str, embeds: list | None = None):
    httpx.post(f"{API}/channels/{channel_id}/messages", headers=_h(), timeout=20,
               json={"content": content[:2000], "embeds": embeds or [], "allowed_mentions": {"parse": []}}).raise_for_status()


def important(new: list[tuple[int, Deal]]) -> list[tuple[int, Deal]]:
    flights = [(i, d) for i, d in new if d.kind != "hotel" and not d.extra.get("cached") and not d.extra.get("sample")]
    return sorted(flights, key=lambda x: (x[1].price_points or 0, x[1].price_cash or 0))[:MAX_POSTS]


def post_group_deals(group: dict, alert, new: list[tuple[int, Deal]]) -> int:
    """Post a group's important new deals to each linked channel. Returns how many channels got it."""
    if not enabled():
        return 0
    picks = important(new)
    if not picks:
        return 0
    from .notify import deal_embeds
    title = alert.name or f"{alert.origin} → {alert.destination}"
    content = (f"✈️ **{title}** · {group['name']}: {len(picks)} new flight deal{'s' if len(picks) > 1 else ''}. "
               f"Approve in the app before booking; nothing is bought automatically.")
    sent = 0
    for l in links_for(group["id"]):
        try:
            post(l["channel_id"], content, deal_embeds(picks, alert.travelers))
            sent += 1
        except Exception as e:
            print("discord post failed:", l["channel_id"], e)
    return sent


# ---- "@clawdbot stop" without the PC --------------------------------------------------------------

def _me_id() -> str:
    bid = db.get_setting("discord_bot_id")
    if not bid:
        bid = httpx.get(f"{API}/users/@me", headers=_h(), timeout=20).raise_for_status().json()["id"]
        db.set_setting("discord_bot_id", bid)
    return bid


def is_stop(msg: dict, bot_id: str) -> bool:
    mentioned = any(m.get("id") == bot_id for m in msg.get("mentions") or []) or f"<@{bot_id}>" in (msg.get("content") or "")
    text = re.sub(r"<@!?\d+>", " ", msg.get("content") or "").strip().lower()
    return mentioned and re.fullmatch(r"(please\s+)?stop[.!]*", text) is not None


def poll_stops() -> list[str]:
    """Check each linked channel's latest messages for "@clawdbot stop" posted after it was linked."""
    if not enabled():
        return []
    stopped = []
    with db.conn() as c:
        links = c.execute("SELECT * FROM discord_links").fetchall()
    if not links:
        return []
    bot_id = _me_id()
    for l in links:
        try:
            msgs = httpx.get(f"{API}/channels/{l['channel_id']}/messages", params={"limit": 20}, headers=_h(),
                             timeout=20).raise_for_status().json()
        except Exception as e:
            print("discord read failed:", l["channel_id"], e)
            continue
        linked = datetime.strptime(l["linked_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        for m in msgs:
            when = datetime.fromisoformat(m.get("timestamp", "1970-01-01T00:00:00+00:00"))
            if when > linked and is_stop(m, bot_id):
                g = unlink(l["channel_id"])
                stopped.append(l["channel_id"])
                try:
                    post(l["channel_id"], f"Okay, I stopped posting {g['name'] if g else 'trip'} deals here. "
                                          "Post the group key again to turn it back on.")
                except Exception:
                    pass
                break
    return stopped
