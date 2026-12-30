# Run Flight Tracker on your Home Assistant Raspberry Pi

Flight Tracker is packaged as a Home Assistant **app** (what used to be called an add-on). It runs next to
Home Assistant, keeps its data in the app's own storage (included in HA backups), and is shared with family
through the Cloudflared app you already use, on its own address such as `https://flights.yourdomain.com`.

**Which Pi:** a Pi 4 or Pi 5 is ideal. A Pi 3 works too. The app uses about 80 MB of memory.
The first install builds the app on the Pi and takes roughly 5–10 minutes.

## 1. Install the app

Your repo is private, so Home Assistant can't fetch it from the App store by URL. Install it as a **local app**:

1. In Home Assistant, install the **Terminal & SSH** app (Settings > Apps > App store) and open its terminal.
2. Create a GitHub token that can only read this repo: GitHub > Settings > Developer settings >
   Fine-grained tokens > Generate. Repository access: only `flight-tracker`. Permissions: Contents, read-only.
3. In the terminal run (paste your token in place of `TOKEN`):
   ```
   cd /local_apps && git clone https://TOKEN@github.com/acheung49/flight-tracker.git
   ```
4. Settings > Apps > App store > ⋮ (top right) > **Check for updates**. **Flight Tracker** appears under
   **Local apps**. Open it and click **Install**.

*Alternative:* if you ever make the repo public, you can skip the token and add
`https://github.com/acheung49/flight-tracker` under App store > ⋮ > **Repositories** instead.
Remove your personal trip from `flight_tracker/tracker/seed.py` before doing that.

## 2. Settings

On the app's **Configuration** tab:
- `tracker_base_url`: start with `http://homeassistant.local:8099`; change it to your Cloudflare address after step 4.
- `admin_emails`: your email (comma-separate if more than one admin).
- API keys and the Gmail address + [app password](https://myaccount.google.com/apppasswords) for emails.

Click **Start**, turn on **Start on boot** and **Watchdog**, then **Open web UI**.
Without email settings, the sign-in link is shown on screen (fine for testing at home).

## 3. Load your trip (optional)
Sign in, open **People**, and press **Load preset trip alerts**. Or just create the alerts in the app.

## 4. Share it with family through Cloudflared

**No Cloudflared yet?** You need a domain on Cloudflare (Cloudflare dashboard > Domain Registration, about $10/year).
1. Cloudflare dashboard > **Zero Trust** (free plan) > Networks > Tunnels > **Create a tunnel** > Cloudflared, name it `home`.
   Copy just the token after `--token` from the install command shown.
2. Add a public hostname: subdomain `flights`, your domain, service **HTTP**, URL `local-flight-tracker:8000`.
3. Home Assistant > Settings > Apps > App store > ⋮ > Repositories > add `https://github.com/homeassistant-apps/repository`.
   Install **Cloudflared**, set `tunnel_token`, Start. The log should show a registered tunnel connection.

Already running Cloudflared? Use whichever matches your setup:

The app listens on port **8099** on the Pi, and on `local-flight-tracker:8000` inside Home Assistant's network
(check the exact **Hostname** on the app's Info page).

**If your Cloudflared app uses `additional_hosts`** (a locally managed tunnel), add to its Configuration:
```yaml
additional_hosts:
  - hostname: flights.yourdomain.com
    service: http://local-flight-tracker:8000
```
Restart the Cloudflared app. It creates the DNS record for you.

**If your Cloudflared app uses a `tunnel_token`** (managed in Cloudflare), add a route in the Cloudflare
Zero Trust dashboard instead: Networks > Tunnels > your tunnel > Public hostnames > Add:
subdomain `flights`, service `HTTP`, URL `local-flight-tracker:8000`.

Then set `tracker_base_url` to `https://flights.yourdomain.com`, restart Flight Tracker, sign in there,
and invite people from the **People** page. Family only gets the Flight Tracker address. Your Home Assistant
login and dashboard stay separate.

For "Continue with Google", use redirect URI `https://flights.yourdomain.com/auth/google/callback`.

## 5. Updates
```
cd /local_apps/flight-tracker && git pull
```
Then on the app's page click **Rebuild** (or **Update** when the version number changed).

## 6. Backups
- Everything the app stores (accounts, alerts, deals, trip plans, its signing key) is in its data folder, which Home Assistant
  includes when you back up the **Flight Tracker** app (full backups include it automatically).
- The code itself lives on GitHub. Known Home Assistant issue: restoring a backup doesn't bring back the `/local_apps`
  folder for local apps. After a restore, re-run the `git clone` from step 1, then restore the app.

## Things to know
- If the Pi or your home internet is down, alerts pause and family can't open the app. Render (see the README) is the fallback.
- Home Assistant's own backups and updates restart apps briefly. Nothing is lost.
