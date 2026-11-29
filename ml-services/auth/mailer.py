"""Transactional email provider abstraction (Resend, Postmark, SES/SMTP, Console Dev)."""

import json
import os
import smtplib
import urllib.request
from email.message import EmailMessage
from typing import Optional

from .security import log_auth_event


class EmailProvider:
    def __init__(self) -> None:
        self.provider = os.getenv("AUTH_EMAIL_PROVIDER", "console").strip().lower()
        self.sender = os.getenv("AUTH_EMAIL_FROM", "no-reply@auth.resulistic.local").strip()
        self.dev_preview_otps: dict[str, str] = {}

    def send_otp(self, to_email: str, otp: str, ttl_minutes: int = 10) -> None:
        subject = "Your ResuListic verification code"
        text = (
            f"Your one-time verification code is: {otp}\n\n"
            f"This code expires in {ttl_minutes} minutes and can only be used once.\n"
            "If you did not request this code, you can safely ignore this email."
        )
        self._dispatch(to_email, subject, text, dev_code=otp)

    def send_email_change_alert(self, old_email: str, new_email_masked: str) -> None:
        subject = "Security Alert: Email change requested on ResuListic"
        text = (
            f"A request was made to change your ResuListic email address to {new_email_masked}.\n"
            "If this was not you, please log out of all devices immediately."
        )
        self._dispatch(old_email, subject, text)

    def send_email_change_verification(self, new_email: str, token: str, ttl_minutes: int = 15) -> None:
        subject = "Confirm your new ResuListic email address"
        text = (
            f"Use this confirmation token to verify your new email address:\n\n{token}\n\n"
            f"This token expires in {ttl_minutes} minutes and can only be used once."
        )
        self._dispatch(new_email, subject, text, dev_code=token)

    def _dispatch(self, to_email: str, subject: str, body_text: str, dev_code: Optional[str] = None) -> None:
        if self.provider == "resend":
            api_key = os.getenv("RESEND_API_KEY", "").strip()
            if not api_key:
                raise RuntimeError("RESEND_API_KEY is not configured.")
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=json.dumps({"from": self.sender, "to": [to_email], "subject": subject, "text": body_text}).encode("utf-8"),
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status >= 400:
                    raise RuntimeError(f"Resend returned HTTP {resp.status}")
            return

        if self.provider == "postmark":
            token = os.getenv("POSTMARK_SERVER_TOKEN", "").strip()
            if not token:
                raise RuntimeError("POSTMARK_SERVER_TOKEN is not configured.")
            req = urllib.request.Request(
                "https://api.postmarkapp.com/email",
                data=json.dumps({"From": self.sender, "To": to_email, "Subject": subject, "TextBody": body_text}).encode("utf-8"),
                headers={"X-Postmark-Server-Token": token, "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status >= 400:
                    raise RuntimeError(f"Postmark returned HTTP {resp.status}")
            return

        if self.provider in ("smtp", "ses"):
            host = os.getenv("SMTP_HOST", "").strip()
            port = int(os.getenv("SMTP_PORT", "587"))
            user = os.getenv("SMTP_USER", "").strip()
            password = os.getenv("SMTP_PASS", "").strip()
            if not host or not user or not password:
                raise RuntimeError("SMTP_HOST / SMTP_USER / SMTP_PASS must be configured.")
            msg = EmailMessage()
            msg["From"] = self.sender
            msg["To"] = to_email
            msg["Subject"] = subject
            msg.set_content(body_text)
            with smtplib.SMTP(host, port, timeout=10) as server:
                server.starttls()
                server.login(user, password)
                server.send_message(msg)
            return

        # Local dev console mode: NEVER log the raw OTP/token in stdout logs; store only in-memory for dev preview if enabled
        if dev_code and os.getenv("ALLOW_DEV_OTP_PREVIEW", "1") == "1":
            self.dev_preview_otps[to_email.lower()] = dev_code
        log_auth_event("email_dispatched_console", email=to_email, detail=f"subject={subject}")
