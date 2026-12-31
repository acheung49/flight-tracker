# Flight Tracker

Personal alerts for business-class award seats (points), economy cash fares, and hotels at the destination.
Replaces a paid award-alert subscription.

## Filters per alert
Origin/destination (multiple airports), date range, minimum cabin, travelers, max stops,
**min % of trip in business or higher**, **max fees**, **max points**, airlines, loyalty programs,
hotel nightly budget, minimum rating, city and its own check-in/check-out dates. Notifications by email, phone push (ntfy) and SMS (Twilio).

## Data sources
| What | Source | Cost |
|---|---|---|
| Award availability | [seats.aero Pro API](https://developers.seats.aero/reference) (cached search, 1,000 calls/day, personal use) | Pro subscription |
| Cash fares | SerpApi Google Flights | free 250 searches/mo, then $25/mo |
| Hotels | SerpApi Google Hotels | same quota |

With no keys set, every source returns **sample data** so you can try the app.

## Price predictions
"Price outlook" flags watched routes that may get cheaper soon, always labelled as a prediction with the reasons
(Google Flights' usual price range, prices we've seen, the same route last year, US DOT past-year fares for US
routes, jet fuel and oil trends from FRED, sale seasons, headlines). If the price hits the target it's
marked as came true; if the deadline passes first it shows a "didn't pan out" banner for `PREDICTION_KEEP_DAYS`
(default 14) and then retires. See `tracker/predict.py`.

## More cash-fare sources
Optional: SearchApi.io (same Google Flights data, used when SerpApi's monthly budget is spent). Each source has a monthly
search budget in Configuration; usage shows on the People page. Travelpayouts (free) adds cached economy
prices, marked "cached" and never emailed, mainly to fill route history. See `tracker/providers/cash.py`.

## Buying on approval
No airline or loyalty program offers a public API for booking awards, so this app **never buys or redeems anything**.
Each deal has an **Approve** step: you tick a box naming the exact flights, the approval is logged, and the
program's booking page opens set to that itinerary so you finish the purchase yourself.

## Sharing with friends and family
- **Invite-only accounts, no passwords.** People sign in with Google or a one-time link emailed to them.
  Whoever is in `ADMIN_EMAILS` sees a **People** page to invite or remove others. Each person sees only their own alerts and approvals, and alert emails go to their own address.
- **Trip groups.** Anyone can start a group on the **Groups** page and add people by email (that also lets them sign in). Pick the group under "Who's this alert for?" and every member sees the alert and gets the email when a deal shows up. The deal page shows who in the group approved or passed. Only the alert's creator or the group's creator can edit or delete it; members can leave any time.
- **Trip planner.** The **Trips** page puts places on a map and plans each day: order by distance, opening hours or ideal time, see travel times on the route, spot food or sights near a stop, and import a whole Google Sheet by link. A trip is private until you share it with a trip group; then everyone in the group can edit it. If two people edit at once, both sets of changes are kept.
- **Guided setup.** "New alert" walks through from, to, when, points or cash, seat, budget and hotels, in plain language with sensible defaults. Everything else is under **More options**.
- **Home-screen app.** It's an installable web app: on iPhone open it in Safari, tap Share, then "Add to Home Screen"; on Android tap ⋮ then "Install app".
- Phone push and SMS settings belong to the site owner, so they only fire for admin alerts for now. Everyone gets email.
- seats.aero's Pro API is licensed for personal, non-commercial use. Check its terms before relying on one key for a group.

## Run it on your Home Assistant Raspberry Pi (recommended, free)
The `flight_tracker/` folder is a Home Assistant app. See **[docs/home-assistant.md](docs/home-assistant.md)**
for install, settings, sharing through Cloudflared, updates and backups.

## Put it online with Render instead (about $7.25/month)
1. Sign up at render.com and connect GitHub.
2. **New > Blueprint**, pick this repo. Render reads `render.yaml` and creates the service with a 1 GB disk.
3. Fill in the env vars it asks for: `TRACKER_BASE_URL` (your `https://….onrender.com` address), `ADMIN_EMAILS`, the API keys,
   and `SMTP_USER` / `SMTP_PASSWORD` (a Gmail app password, so sign-in links and alerts can be emailed).
4. Optional Google sign-in: in Google Cloud Console > APIs & Services > Credentials, create an OAuth client (Web application)
   with redirect URI `https://YOUR-URL/auth/google/callback`, then set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
5. Open the URL, sign in with your email, then invite people on the People page.

Fly.io works too: see `fly.toml`.

## Run it on your own computer (for testing)
```bash
git clone <this repo> && cd flight-tracker
python3 -m venv .venv && source .venv/bin/activate
pip install -r flight_tracker/requirements.txt pytest
cp .env.example flight_tracker/.env   # add keys when you have them
cd flight_tracker && uvicorn tracker.app:app --port 8000
```
On Windows (PowerShell), after installing Python from python.org:
```powershell
git clone <this repo>; cd flight-tracker
py -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r flight_tracker\requirements.txt pytest
copy .env.example flight_tracker\.env
cd flight_tracker; uvicorn tracker.app:app --port 8000
```
Open http://localhost:8000. Put your email in `ADMIN_EMAILS` in `.env`; without email settings the sign-in link is shown on screen.

To preload the June 2027 wedding trip (Bay Area → Shanghai, Shanghai → Da Nang, Vietnam → Bay Area, plus hotels in Shanghai and Da Nang): `python -m tracker.seed` (from `flight_tracker/`) (adds them to the first `ADMIN_EMAILS` account), or edit `flight_tracker/tracker/seed.py` first. The app re-checks every alert every `CHECK_INTERVAL_MINUTES` while it runs.
To check from cron instead: `python -m tracker.runner` (once) or `python -m tracker.runner --loop`.

Tests: `python -m pytest -q`

## Notes
- seats.aero `TotalTaxes` is treated as cents (`SEATS_AERO_TAX_DIVISOR=100`). Verify against the seats.aero website on your first real result.
- Cash-fare alerts search at most 7 departure dates per check to save SerpApi quota.
- Premium % uses seats.aero's `MixedCabinPct` (share of distance below the cabin), or segment distances when that's missing.
