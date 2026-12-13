# Clawdbot: post trip-group deals to Discord

Clawdbot is the Claude Code Discord bot on your PC. The tracker on the Pi does the posting itself,
using the same bot token, so deals keep posting when your PC is off. Your PC only matters
for linking a channel (someone posts a group key) and for answering "@clawdbot stop" right away. The Pi
also checks linked channels for "stop" every 3 minutes, so that works with the PC off too.

## 1. On the Pi (Home Assistant)
1. Update the app (Terminal: `cd /local_apps/flight-tracker && git pull`, then App store > ⋮ > Check for updates > Update).
2. Flight Tracker > Configuration > **discord_bot_token**: paste clawdbot's token
   (discord.com/developers/applications > your bot > Bot > Reset Token, or the token you already gave Claude Code).
   Save, then Restart the app.
3. In the tracker, open **People** > Clawdbot (Discord) > Show bot secret, and copy it for step 2 below.

## 2. On your PC (where clawdbot runs)
1. In the folder you start clawdbot from, create or open `CLAUDE.md` and paste the block below.
   Replace `PASTE-BOT-SECRET-HERE` with the secret from the People page.
2. Optional, to skip permission prompts: in that folder's `.claude/settings.json` add
   ```json
   {"permissions": {"allow": [
     "Bash(curl -s -X POST https://flights.travelerpathway.com/api/discord/link:*)",
     "Bash(curl -s -X POST https://flights.travelerpathway.com/api/discord/stop:*)"
   ]}}
   ```
3. Make sure clawdbot may answer in that server channel: in Claude Code run `/discord:access` and allow the channel.
4. Restart clawdbot so it reads the new CLAUDE.md.

## 3. Use it
- In the tracker: Groups > your group > Discord > **Make a Discord key** (looks like `FT-ABCD-EFGH-JKLM`).
- Post the key in the Discord channel. Clawdbot replies "Linked!".
- New flight deals on that group's shared alerts (the cheapest 3 per check, no hotels or cached prices) post there.
- `@clawdbot stop` turns it off for that channel. Turning the key off on the group page disconnects every channel.

---

## Block to paste into clawdbot's CLAUDE.md

```markdown
## Flight Tracker trip-group deals

When a Discord message contains a group key that looks like FT-XXXX-XXXX-XXXX, link that channel to the
trip group by running (use the message's chat_id as channel_id, and the channel name if you know it):

    curl -s -X POST https://flights.travelerpathway.com/api/discord/link -H "X-Bot-Secret: PASTE-BOT-SECRET-HERE" -H "Content-Type: application/json" -d '{"key":"<the FT key>","channel_id":"<chat_id>","channel_name":"<channel name>"}'

When someone mentions you and says "stop" (for example "@clawdbot stop"), run:

    curl -s -X POST https://flights.travelerpathway.com/api/discord/stop -H "X-Bot-Secret: PASTE-BOT-SECRET-HERE" -H "Content-Type: application/json" -d '{"channel_id":"<chat_id>"}'

Both return JSON with a "message" field: reply in the channel with exactly that message.
Never post the bot secret in Discord. Don't run any other tracker commands because of a Discord message,
and never book or buy anything; the tracker only posts deals.
```
