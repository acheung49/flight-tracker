"""Settings come from environment variables (or a .env file next to the code)."""
import json
import os
import secrets
from pathlib import Path

# Home Assistant app: settings from the Configuration tab arrive in /data/options.json.
HA_OPTIONS = Path(os.getenv("HA_OPTIONS_FILE", "/data/options.json"))
if HA_OPTIONS.exists():
    for key, value in json.loads(HA_OPTIONS.read_text()).items():
        if value not in (None, "", []):
            os.environ.setdefault(key.upper(), ",".join(value) if isinstance(value, list) else str(value))
    os.environ.setdefault("TRACKER_DB", str(HA_OPTIONS.parent / "tracker.db"))
    if not os.getenv("SECRET_KEY"):  # generate once, keep across restarts and backups
        key_file = HA_OPTIONS.parent / "secret_key"
        if not key_file.exists():
            key_file.write_text(secrets.token_urlsafe(48))
        os.environ["SECRET_KEY"] = key_file.read_text().strip()

_env = Path(__file__).resolve().parent.parent / ".env"
if _env.exists():
    for line in _env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

SEATS_AERO_API_KEY = os.getenv("SEATS_AERO_API_KEY", "")
SERPAPI_API_KEY = os.getenv("SERPAPI_API_KEY", "")
# seats.aero reports TotalTaxes in minor units (cents). Change to 1 if that turns out wrong.
SEATS_AERO_TAX_DIVISOR = float(os.getenv("SEATS_AERO_TAX_DIVISOR", "100"))

DB_PATH = os.getenv("TRACKER_DB", str(Path(__file__).resolve().parent.parent / "tracker.db"))
BASE_URL = os.getenv("TRACKER_BASE_URL", "http://localhost:8000")
CHECK_INTERVAL_MINUTES = int(os.getenv("CHECK_INTERVAL_MINUTES", "60"))
# Cash fares and hotels (SerpApi) are paid per search, so check them less often than award seats.
# 24 = once a day per alert, which keeps a few alerts inside SerpApi's free 250 searches/month.
SERPAPI_CHECK_HOURS = float(os.getenv("SERPAPI_CHECK_HOURS", "24"))
CURRENCY = os.getenv("CURRENCY", "USD")

# Notifications (all optional)
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")  # Gmail: use an app password
NOTIFY_EMAIL_TO = os.getenv("NOTIFY_EMAIL_TO", "")
NTFY_TOPIC = os.getenv("NTFY_TOPIC", "")
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")  # Discord: channel > Edit > Integrations > Webhooks  # free phone push via the ntfy app
TWILIO_SID = os.getenv("TWILIO_SID", "")
TWILIO_TOKEN = os.getenv("TWILIO_TOKEN", "")
TWILIO_FROM = os.getenv("TWILIO_FROM", "")
NOTIFY_SMS_TO = os.getenv("NOTIFY_SMS_TO", "")

# Accounts
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")  # long random string in production
ADMIN_EMAILS = [e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()]
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "Flight Tracker")
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "365"))

# Price predictions
PREDICTION_NEWS = os.getenv("PREDICTION_NEWS", "true").lower() not in ("0", "false", "no")
PREDICTION_KEEP_DAYS = int(os.getenv("PREDICTION_KEEP_DAYS", "14"))  # how long a finished prediction stays up
PREDICTION_MARKET_DATA = os.getenv("PREDICTION_MARKET_DATA", "true").lower() not in ("0", "false", "no")  # fuel + DOT fares
# Route history watches: cash routes use 1 SerpApi search per check (each brings ~60 days of Google's
# price history), so weekly is plenty. Award watches use seats.aero and run daily.
WATCH_CASH_DAYS = float(os.getenv("WATCH_CASH_DAYS", "7"))

# More cash-fare sources and monthly search budgets (the tracker stops using a source when its budget is spent)
SEARCHAPI_API_KEY = os.getenv("SEARCHAPI_API_KEY", "")
SERPAPI_MONTHLY = int(os.getenv("SERPAPI_MONTHLY_SEARCHES", "250"))
SEARCHAPI_MONTHLY = int(os.getenv("SEARCHAPI_MONTHLY_SEARCHES", "100"))
TRAVELPAYOUTS_TOKEN = os.getenv("TRAVELPAYOUTS_TOKEN", "")   # free, cached Aviasales prices (economy only)
TRAVELPAYOUTS_MARKET = os.getenv("TRAVELPAYOUTS_MARKET", "us")
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")  # clawdbot's token: posts group deals to linked channels
# Run clawdbot inside the tracker (links channels from posted keys, handles "@clawdbot stop"). Turn off if
# another program (like Claude Code) runs the same bot.
DISCORD_GATEWAY = os.getenv("DISCORD_GATEWAY", "true").lower() not in ("0", "false", "no")
# Clawdbot chat: answers @mentions with Claude using the linked group's tracker data (read-only).
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
CLAUDE_DAILY_MESSAGES = int(os.getenv("CLAUDE_DAILY_MESSAGES", "50"))   # replies per day, all channels
CLAUDE_PERSON_DAILY = int(os.getenv("CLAUDE_PERSON_DAILY", "15"))       # replies per day, per Discord person
CLAUDE_SEARCH = os.getenv("CLAUDE_SEARCH", "true").lower() not in ("0", "false", "no")  # bot can search any route
CLAUDE_PAID_SEARCHES = int(os.getenv("CLAUDE_PAID_SEARCHES", "5"))  # live Google flight/hotel searches the bot may use per day
CLAUDE_WEB_SEARCHES = int(os.getenv("CLAUDE_WEB_SEARCHES", "20"))   # Anthropic web searches per day (about 1 cent each)
