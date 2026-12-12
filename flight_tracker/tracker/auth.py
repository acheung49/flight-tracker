"""Passwordless sign-in: Google, or a one-time link sent by email. Invite-only.

Who can sign in: anyone in ADMIN_EMAILS, plus anyone an admin has invited on the
People page. Removing an invite stops that person signing in again. Sessions are a signed cookie holding the user id."""
from __future__ import annotations
import base64
import hashlib
import hmac
import secrets
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlencode
import httpx
from fastapi import Request
from . import config, db

COOKIE = "ft_session"
LINK_MINUTES = 15


# ---- session cookie ---------------------------------------------------------

def _sign(value: str) -> str:
    mac = hmac.new(config.SECRET_KEY.encode(), value.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def make_session(user_id: int) -> str:
    value = f"{user_id}.{int(time.time())}"
    return f"{value}.{_sign(value)}"


def read_session(token: str | None) -> int | None:
    try:
        uid, ts, sig = (token or "").split(".")
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _sign(f"{uid}.{ts}")):
        return None
    if time.time() - int(ts) > config.SESSION_DAYS * 86400:
        return None
    return int(uid)


def current_user(request: Request):
    uid = read_session(request.cookies.get(COOKIE))
    return db.get_user(uid) if uid else None


def cookie_kwargs() -> dict:
    return dict(httponly=True, samesite="lax", secure=config.BASE_URL.startswith("https"),
                max_age=config.SESSION_DAYS * 86400)


# ---- who may sign in --------------------------------------------------------

def is_admin_email(email: str) -> bool:
    return email.lower().strip() in config.ADMIN_EMAILS


def may_sign_in(email: str) -> bool:
    email = email.lower().strip()
    return bool(email) and (is_admin_email(email) or db.is_invited(email))


def sign_in(email: str, name: str = "") -> int:
    return db.upsert_user(email, name, is_admin=is_admin_email(email))


# ---- email link -------------------------------------------------------------

def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _utc(minutes: float = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")


def send_login_link(email: str) -> str | None:
    """Email a one-time link. Returns the link itself only when email isn't set up
    (local testing), so it can be shown on screen instead."""
    email = email.lower().strip()
    if not may_sign_in(email):
        return None
    # at most one link per minute per address
    if db.recent_login_token(email, _utc(LINK_MINUTES - 1)):
        return None
    token = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.save_login_token(_hash(token), email, _utc(LINK_MINUTES), _hash(f"{email}:{code}"))
    link = f"{config.BASE_URL}/login/verify?token={token}"
    if not (config.SMTP_USER and config.SMTP_PASSWORD):
        print(f"[login for {email}] code {code}  link {link}")
        return link
    msg = EmailMessage()
    msg["Subject"] = f"{code} is your Flight Tracker sign-in code"
    msg["From"] = f"{config.SMTP_FROM_NAME} <{config.SMTP_USER}>"
    msg["To"] = email
    msg.set_content(f"Your sign-in code is: {code}\n\n"
                    "Type it into Flight Tracker, or tap this link to sign in on this device:\n\n"
                    f"{link}\n\n"
                    f"The code and link work once and expire in {LINK_MINUTES} minutes. "
                    "If you didn't ask for it, you can ignore this email.")
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as s:
        s.starttls()
        s.login(config.SMTP_USER, config.SMTP_PASSWORD)
        s.send_message(msg)
    return None


def verify_login_code(email: str, code: str) -> bool:
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    return len(code) == 6 and db.use_login_code(email.lower().strip(), _hash(f"{email.lower().strip()}:{code}"))


def verify_login_token(token: str) -> str | None:
    return db.use_login_token(_hash(token or ""))


# ---- Google -----------------------------------------------------------------

def google_enabled() -> bool:
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET)


def google_redirect_uri() -> str:
    return f"{config.BASE_URL}/auth/google/callback"


def google_auth_url(state: str) -> str:
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": config.GOOGLE_CLIENT_ID, "redirect_uri": google_redirect_uri(), "response_type": "code",
        "scope": "openid email profile", "state": state, "prompt": "select_account"})


def google_exchange(code: str) -> dict:
    """Swap the code for tokens, then read the verified email and name."""
    tok = httpx.post("https://oauth2.googleapis.com/token", data={
        "code": code, "client_id": config.GOOGLE_CLIENT_ID, "client_secret": config.GOOGLE_CLIENT_SECRET,
        "redirect_uri": google_redirect_uri(), "grant_type": "authorization_code"}, timeout=20).raise_for_status().json()
    info = httpx.get("https://openidconnect.googleapis.com/v1/userinfo",
                     headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=20).raise_for_status().json()
    if not info.get("email_verified"):
        raise ValueError("Google account email is not verified")
    return {"email": info["email"].lower(), "name": info.get("name", "")}
