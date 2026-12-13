"""Clawdbot's brain, running inside the tracker on the Pi. It connects to Discord with the bot token and:
  - links a channel when someone posts a group key (FT-XXXX-XXXX-XXXX) there,
  - unlinks it on "@clawdbot stop".
Nothing else: it doesn't chat, and it can't book or buy anything. Needs "Message Content Intent"
turned on for the bot in the Discord Developer Portal."""
from __future__ import annotations
import asyncio
import re
import threading
from . import discord_bot

HELP = ("Hi! I post trip-group flight deals. To get them here, make a Discord key on your group's page in "
        "Flight Tracker and post it in this channel. Say \"@clawdbot stop\" to turn them off.")


def handle(content: str, channel_id: str, channel_name: str, mentioned: bool) -> str | None:
    """What clawdbot should reply to a message, or None to stay quiet."""
    key = discord_bot.KEY_RE.search((content or "").upper())
    if key:
        g = discord_bot.link(key.group(0), channel_id, channel_name)
        if not g:
            return "That key isn't valid or was turned off. Make a new one on the group's page in Flight Tracker."
        return (f"Linked! I'll post important flight deals for **{g['name']}** here. "
                f"Say \"@clawdbot stop\" to turn it off.")
    if mentioned:
        text = re.sub(r"<@[!&]?\d+>", " ", content or "").strip().lower()
        if re.fullmatch(r"(please\s+)?stop[.!]*", text):
            g = discord_bot.unlink(channel_id)
            if not g:
                return "This channel isn't getting any trip deals."
            return f"Okay, I stopped posting **{g['name']}** deals here. Post the group key again to turn it back on."
        return HELP
    return None


def _run(token: str):
    import discord
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        print(f"clawdbot connected to Discord as {client.user}")

    @client.event
    async def on_message(msg):
        if msg.author.bot or not msg.guild:
            return
        mentioned = client.user in msg.mentions
        reply = await asyncio.to_thread(handle, msg.content, str(msg.channel.id), getattr(msg.channel, "name", ""), mentioned)
        if reply:
            await msg.channel.send(reply, allowed_mentions=discord.AllowedMentions.none())

    asyncio.run(client.start(token))


def start(token: str):
    def loop():
        import time
        while True:  # reconnect after crashes (bad token, network), slowly
            try:
                _run(token)
            except Exception as e:
                print("clawdbot gateway error:", e)
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="clawdbot").start()
