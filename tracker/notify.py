"""Email (SMTP, e.g. Gmail app password), phone push (ntfy.sh), SMS (Twilio). All optional."""
from __future__ import annotations
import smtplib
from email.message import EmailMessage
import httpx
from . import config
from .models import Alert, Deal


def describe(d: Deal) -> str:
    if d.kind == "award":
        price = f"{d.price_points:,} pts + {d.currency} {d.price_cash or 0:,.0f}"
        more = f"{d.stops} stop(s), {d.premium_pct:.0f}% {d.cabin}" if d.premium_pct is not None else f"{d.stops} stop(s)"
        seats = f", {d.seats_left} seat(s) left" if d.seats_left else ""
        return f"{d.date} {d.title}: {price} ({more}{seats}) via {', '.join(d.carriers)}"
    if d.kind == "hotel":
        return f"{d.title}: {d.currency} {d.price_cash:,.0f}/night, rating {d.extra.get('rating')}"
    return f"{d.date} {d.title}: {d.currency} {d.price_cash:,.0f}, {d.stops} stop(s)"


def send(alert: Alert, new: list[tuple[int, Deal]]) -> list[str]:
    if not new:
        return []
    sent = []
    subject = f"✈ {len(new)} new deal(s): {alert.origin} → {alert.destination}"
    lines = [f"• {describe(d)}\n  Review & approve: {config.BASE_URL}/deals/{i}" for i, d in new[:15]]
    body = "\n".join(lines)

    if alert.notify_email and config.SMTP_USER and config.NOTIFY_EMAIL_TO:
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, config.SMTP_USER, config.NOTIFY_EMAIL_TO
        msg.set_content(body)
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as s:
            s.starttls()
            s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(msg)
        sent.append("email")

    if alert.notify_push and config.NTFY_TOPIC:
        best_id, best = new[0]
        httpx.post(f"https://ntfy.sh/{config.NTFY_TOPIC}", content=body[:3500].encode(),
                   headers={"Title": subject.encode("ascii", "ignore").decode().strip(),
                            "Click": f"{config.BASE_URL}/deals/{best_id}", "Tags": "airplane"}, timeout=20)
        sent.append("push")

    if alert.notify_sms and config.TWILIO_SID and config.NOTIFY_SMS_TO:
        best_id, best = new[0]
        text = f"{subject}\nBest: {describe(best)}\n{config.BASE_URL}/deals/{best_id}"
        httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_SID}/Messages.json",
                   data={"From": config.TWILIO_FROM, "To": config.NOTIFY_SMS_TO, "Body": text[:1500]},
                   auth=(config.TWILIO_SID, config.TWILIO_TOKEN), timeout=20)
        sent.append("sms")
    return sent
