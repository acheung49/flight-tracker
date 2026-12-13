# Clawdbot: post trip-group deals to Discord

The tracker on the Pi runs clawdbot itself. Nothing needs to run on your PC.
It links a channel when someone posts a group key there, posts the group's best new flight deals,
and stops on "@clawdbot stop". It doesn't chat and it can't book or buy anything.

## 1. Discord Developer Portal (one time)
1. discord.com/developers/applications > clawdbot > **Bot**.
2. Turn on **Message Content Intent** (under Privileged Gateway Intents), then Save Changes.
3. Press **Reset Token**, copy the token (you'll paste it in step 2). Treat it like a password.
4. Make sure clawdbot is in your server and can see the channel: OAuth2 > URL Generator > scope **bot**,
   permissions **View Channels, Send Messages, Embed Links, Read Message History** > open the URL > pick the server.
   For a private channel, add clawdbot in the channel's Permissions.

## 2. Home Assistant (Pi)
1. Update: Terminal `cd /local_apps/flight-tracker && git pull`, then App store > ⋮ > Check for updates > Update.
2. Flight Tracker > Configuration > **discord_bot_token**: paste the token. Save, then Restart.
3. Log tab should show `clawdbot connected to Discord as clawdbot#...`, and clawdbot shows as online in Discord.

## 3. Use it
- Tracker: Groups > your group > Discord > **Make a Discord key** (looks like `FT-ABCD-EFGH-JKLM`).
- Post the key in the channel. Clawdbot replies "Linked!".
- New flight deals on the group's shared alerts (the cheapest 3 per check; never hotels or cached prices) post there.
- `@clawdbot stop` turns it off for that channel. "Turn off key" on the group page disconnects every channel.

## Optional: later running clawdbot from Claude Code instead
If you ever run the same bot through Claude Code's Discord plugin, set **discord_gateway** to false so the two
don't both answer. The tracker keeps posting deals either way, and Claude Code can link/stop channels with:

    curl -s -X POST https://flights.travelerpathway.com/api/discord/link -H "X-Bot-Secret: <People page secret>" -H "Content-Type: application/json" -d '{"key":"FT-...","channel_id":"<chat_id>"}'
    curl -s -X POST https://flights.travelerpathway.com/api/discord/stop -H "X-Bot-Secret: <People page secret>" -H "Content-Type: application/json" -d '{"channel_id":"<chat_id>"}'


## Chat with Claude (optional, v0.12.0+)

With **anthropic_api_key** set in Configuration, any @mention of clawdbot that isn't a key or "stop" gets an
answer from Claude, for example "@clawdbot what's the cheapest way to Tokyo right now?". Claude sees only the
alerts, latest deals and predictions of the trip group linked to that channel (no emails, no other groups),
plus the last few messages of the chat. It answers travel questions and brief small talk, and it can't book,
buy, change alerts or message anyone.

Cost control: **claude_daily_messages** (default 50 replies a day for everyone) and **claude_person_daily**
(default 15 per person). The People page shows today's count. **claude_model** defaults to claude-opus-5-5;
claude-haiku-5-5 costs far less per reply. Requests to Opus/Sonnet use Anthropic's server-side fallback, so a
reply a safety filter declines is retried on another model instead of failing.


### Live searches (v0.14.0+)

Clawdbot can also search on its own, for routes and cities nobody saved:
- **Flights** ("@clawdbot cheapest SFO to Shanghai in June?"): points via seats.aero (whole date range, one call);
  cash via Travelpayouts cached fares (free) plus one live Google Flights search for the first date while
  **claude_paid_searches** lasts (default 5 a day, also counted in the SerpApi/SearchApi monthly budget).
- **Hotels** ("@clawdbot hotels in Hoi An June 10-14"): Google Hotels through SerpApi, one paid search each,
  sharing the same **claude_paid_searches** allowance.
- **Web** (strikes, weather, visa or baggage rules): Anthropic's web search, up to 2 per message and
  **claude_web_searches** a day (default 20, roughly 1 to 5 cents each).
Set **claude_search** to false to turn all of this off. Nothing it does can book or buy.
