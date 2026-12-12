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

## Buying on approval
No airline or loyalty program offers a public API for booking awards, so this app **never buys or redeems anything**.
Each deal has an **Approve** step: you tick a box naming the exact flights, the approval is logged, and the
program's booking page opens set to that itinerary so you finish the purchase yourself.

## Run it on your Mac
```bash
git clone <this repo> && cd flight-tracker
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add keys when you have them
uvicorn tracker.app:app --port 8000
```
Open http://localhost:8000.

To preload the June 2027 wedding trip (Bay Area → Shanghai, Shanghai → Da Nang, Vietnam → Bay Area, plus hotels in Shanghai and Da Nang): `python -m tracker.seed`, or edit `tracker/seed.py` first. The app re-checks every alert every `CHECK_INTERVAL_MINUTES` while it runs.
To check from cron instead: `python -m tracker.runner` (once) or `python -m tracker.runner --loop`.

Tests: `python -m pytest -q`

## Notes
- seats.aero `TotalTaxes` is treated as cents (`SEATS_AERO_TAX_DIVISOR=100`). Verify against the seats.aero website on your first real result.
- Cash-fare alerts search at most 7 departure dates per check to save SerpApi quota.
- Premium % uses seats.aero's `MixedCabinPct` (share of distance below the cabin), or segment distances when that's missing.
