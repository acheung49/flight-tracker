# Flight Tracker

Alerts for award seats (points), cheap cash fares and hotels. Invite-only accounts for family.

## Settings (Configuration tab)
- **tracker_base_url**: the address people open. Use your Cloudflare address once it's set up,
  e.g. `https://flights.yourdomain.com`. Sign-in links and alert emails use it.
- **admin_emails**: your email. You can sign in and invite others from the People page.
- **seats_aero_api_key**, **serpapi_api_key**: data sources. Leave blank to see sample data.
- **searchapi_api_key** (optional): a second Google Flights source (searchapi.io), used when SerpApi's monthly budget runs out.
- **travelpayouts_token** (optional, free): cached economy prices from Aviasales (Travelpayouts). Shown as "cached", never emailed, and used to fill route history daily so route history watches only need a paid Google Flights search every 4 weeks. **travelpayouts_market** defaults to `us`.
- **serpapi_monthly_searches**, **searchapi_monthly_searches**: how many searches each source may use per calendar month. When one runs out, the next takes over. Usage shows on the People page.
- **smtp_user**, **smtp_password**: a Gmail address and a Gmail app password, for sign-in links and alerts.
- **google_client_id**, **google_client_secret** (optional): adds "Continue with Google".
- **discord_webhook_url** (optional): posts your new deals to a Discord channel. In Discord: channel settings > Integrations > Webhooks > New Webhook > Copy URL.
- **discord_bot_token** (optional): clawdbot's Discord bot token. Lets trip groups post their best new flight deals to a Discord channel by posting the group's key there. The tracker runs clawdbot itself (turn on "Message Content Intent" for the bot in the Discord Developer Portal). Set **discord_gateway** to false only if another program runs the same bot. Setup: docs/clawdbot.md in the repo.
- **anthropic_api_key** (optional): lets clawdbot answer @mentions with Claude, using only the tracker data of the trip group linked to that channel. It can't book, buy or change alerts. Get a key at console.anthropic.com > API keys (needs prepaid credits). **claude_model** (default claude-opus-5-5; claude-haiku-5-5 is far cheaper), **claude_daily_messages** (replies per day for everyone, default 50) and **claude_person_daily** (per Discord person, default 15) keep the bill predictable. Set claude_daily_messages to 0 to turn chat off. Clawdbot can also run its own flight, hotel and web searches for any route: **claude_search** (on/off), **claude_paid_searches** (live Google flight/hotel searches per day, default 5) and **claude_web_searches** (web searches per day, default 20).
- **check_interval_minutes**: how often award (points) alerts are re-checked. 0 turns checking off.
- **serpapi_check_hours**: how often cash-fare and hotel searches run per alert (default 24 = daily).
  SerpApi's free plan is 250 searches/month; each cash alert uses up to 7 searches per check (one per date) and each hotel watch uses 1.
- **prediction_news**: read free Google News headlines (once a day per destination) to help price predictions. Turn off to use price data only.
- **prediction_market_data**: use free outside data in predictions: jet fuel and Brent oil prices (FRED, daily) and past years' average fares for US routes (US DOT, monthly). Turn off to skip.
- **prediction_keep_days**: how long a finished prediction stays on screen with its "came true" or "didn't pan out" banner (default 14).

## Trips
The **Trips** page plans a trip day by day on a map. Import a Google Sheet (shared as "Anyone with the link"), an
Excel or CSV file, or pasted cells, or search for places one at a time. Tabs and columns are recognised by their
headings, and you can correct them before importing. A trip is private until you pick a trip group under
**Trip > Who can see and change it**. Walking, driving and cycling times come from free OpenStreetMap services;
transit times are rough guesses with a link to Google Maps. The page needs an internet connection. No keys or settings are needed.

On a day, the **Food**, **Shop**, **Activity** and **Sights** buttons show places from the trip that aren't on that day,
nearest first, with the date if they are already planned; **Hide planned** leaves only what still needs a day. Use the
arrows or **Order this day by** to change the order, and **Start and end at** to pick another hotel for that day.

## Price predictions
The tracker sometimes guesses that a watched route will get cheaper soon, and shows it under **Price outlook**
with a clear "Prediction" label. Guesses come from Google Flights' typical price range (free with each SerpApi
cash search), prices the tracker has seen itself, what the same route did at the same time last year (the
tracker keeps this history even after an alert is deleted), past years' average fares for US routes (US DOT),
jet fuel and oil price trends, yearly sale seasons and recent headlines. It never makes a guess from seasons,
fuel or news alone; those only raise or lower confidence. There's no free source of past international fares,
so for international routes the "last year" comparison starts working a year after the tracker starts watching. Each guess has a deadline; afterwards it's marked as came true or didn't pan
out, stays up for a while, then disappears. No extra paid searches are used.

## Route history
"Route history" watches only collect prices (no deal emails), so predictions have history to compare against
next year. Cash watches search one date about 8 weeks out once a week (1 SerpApi search each); every Google
Flights search also returns about 60 days of that date's price history, which is saved too. Points watches use
seats.aero once a day. The Bay Area to Tokyo and Osaka watches are added to the owner's account automatically.

Everything is stored in this app's own data folder, so it's included in Home Assistant backups.
