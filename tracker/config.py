"""Settings come from environment variables (or a .env file next to the code)."""
import os
from pathlib import Path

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
CURRENCY = os.getenv("CURRENCY", "USD")

# Notifications (all optional)
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")  # Gmail: use an app password
NOTIFY_EMAIL_TO = os.getenv("NOTIFY_EMAIL_TO", "")
NTFY_TOPIC = os.getenv("NTFY_TOPIC", "")  # free phone push via the ntfy app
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
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "60"))
