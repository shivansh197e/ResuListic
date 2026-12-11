"""Core Email + OTP authentication service, sessions, CSRF, email change, and DPDP deletion."""

import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException
from pymongo.errors import PyMongoError

from .db import AuthStore
from .mailer import EmailProvider
from .security import (
    CONSENT_VERSION,
    constant_time_equals,
    generate_otp,
    generate_token,
    hash_password,
    hash_secret,
    log_auth_event,
    mask_email,
    normalize_email,
    normalize_phone_e164,
    verify_password,
)

OTP_TTL_MINUTES = 10
EMAIL_CHANGE_TTL_MINUTES = 15
RESEND_COOLDOWN_SECONDS = 30
IDLE_TIMEOUT_MINUTES = 30
ABSOLUTE_TIMEOUT_HOURS = 8
REAUTH_WINDOW_MINUTES = 10


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(dt: Any) -> Optional[datetime]:
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except ValueError:
            return None
    if not isinstance(dt, datetime):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class AuthService:
    def __init__(self, store: AuthStore, mailer: EmailProvider) -> None:
        self.store = store
        self.mailer = mailer

    def request_otp(self, raw_email: str, ip: str, marketing_opt_in: bool = False) -> dict[str, Any]:
        started = time.monotonic()
        try:
            email_raw, email_canonical = normalize_email(raw_email)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        if not self.store.check_and_increment_rate_limit(f"otp_req:ip:{ip}", limit=20, window_seconds=600):
            log_auth_event("otp_request_rate_limited", email=email_canonical, ip=ip)
            raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
        if not self.store.check_and_increment_rate_limit(f"otp_req:email:{email_canonical}", limit=5, window_seconds=600):
            log_auth_event("otp_request_rate_limited", email=email_canonical, ip=ip)
            raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")

        now = _utcnow()
        existing_tok = self.store.latest_active_token(email_canonical, "otp")
        cooldown_hit = False
        if existing_tok:
            created = _as_aware(existing_tok.get("created_at"))
            if created and (now - created).total_seconds() < RESEND_COOLDOWN_SECONDS:
                cooldown_hit = True

        if not cooldown_hit:
            otp = generate_otp()
            tok_doc = {
                "_id": f"tok_{uuid.uuid4().hex[:16]}",
                "kind": "otp",
                "email_canonical": email_canonical,
                "token_hash": hash_secret(f"{email_canonical}:{otp}"),
                "attempts": 0,
                "max_attempts": 5,
                "created_at": now,
                "expires_at": now + timedelta(minutes=OTP_TTL_MINUTES),
                "used_at": None,
            }
            self.store.create_auth_token(tok_doc)
            self.mailer.send_otp(email_raw, otp, ttl_minutes=OTP_TTL_MINUTES)
            log_auth_event("otp_sent", email=email_canonical, ip=ip)
        else:
            # Anti-enumeration: identical response & work floor
            _ = hash_secret(f"{email_canonical}:{generate_otp()}")
            log_auth_event("otp_cooldown_noop", email=email_canonical, ip=ip)

        elapsed = time.monotonic() - started
        if elapsed < 0.08:
            time.sleep(0.08 - elapsed)

        return {
            "message": "If that email is valid, a 6-digit verification code has been sent.",
            "expires_in_seconds": OTP_TTL_MINUTES * 60,
            "cooldown_seconds": RESEND_COOLDOWN_SECONDS,
        }

    def verify_otp(self, raw_email: str, otp: str, ip: str, marketing_opt_in: bool = False) -> dict[str, Any]:
        try:
            email_raw, email_canonical = normalize_email(raw_email)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        if not self.store.check_and_increment_rate_limit(f"otp_ver:ip:{ip}", limit=25, window_seconds=600):
            raise HTTPException(status_code=429, detail="Too many verification attempts. Please try again later.")
        if not self.store.check_and_increment_rate_limit(f"otp_ver:email:{email_canonical}", limit=10, window_seconds=600):
            raise HTTPException(status_code=429, detail="Too many verification attempts. Please request a new code.")

        token_hash = hash_secret(f"{email_canonical}:{otp}")
        redeemed = self.store.redeem_token_atomic(email_canonical, "otp", token_hash)
        if not redeemed:
            self.store.record_failed_otp_attempt(email_canonical, "otp")
            log_auth_event("otp_verify_failed", email=email_canonical, ip=ip)
            raise HTTPException(status_code=401, detail="Invalid or expired verification code.")

        user = self.store.upsert_verified_user(
            email_raw=email_raw,
            email_canonical=email_canonical,
            consent_version=CONSENT_VERSION,
            marketing_opt_in=marketing_opt_in,
        )
        session_info = self._issue_new_session(user["_id"], email_canonical)
        log_auth_event("login_success", email=email_canonical, ip=ip)
        return {
            "user": {
                "user_id": user["_id"],
                "full_name": user.get("full_name", ""),
                "email": user["email_raw"],
                "email_masked": mask_email(user["email_raw"]),
                "phone_e164": user.get("phone_e164", ""),
                "email_verified": True,
                "consent_version": user.get("consent_version", CONSENT_VERSION),
            },
            **session_info,
        }

    def login_with_password(self, raw_email: str, password: str, ip: str, marketing_opt_in: bool = False) -> dict[str, Any]:
        """Step 1 of Password + OTP Sign In: verify Argon2id password, then send 6-digit Email OTP."""
        try:
            email_raw, email_canonical = normalize_email(raw_email)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        if not self.store.check_and_increment_rate_limit(f"pw_login:ip:{ip}", limit=20, window_seconds=600):
            raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")
        if not self.store.check_and_increment_rate_limit(f"pw_login:email:{email_canonical}", limit=8, window_seconds=600):
            raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")

        user = self.store.get_user_by_email(email_canonical)
        p_hash = user.get("password_hash", "") if (user and user.get("deleted_at") is None) else ""
        if not verify_password(p_hash, password):
            log_auth_event("password_login_failed", email=email_canonical, ip=ip)
            raise HTTPException(status_code=401, detail="Invalid email or password.")

        return self.request_otp(email_raw, ip=ip, marketing_opt_in=marketing_opt_in)

    def signup_request_otp(
        self,
        full_name: str,
        raw_email: str,
        password: str,
        country_code: str,
        phone_national: str,
        tos_accepted: bool,
        marketing_opt_in: bool,
        ip: str,
    ) -> dict[str, Any]:
        started = time.monotonic()
        if not tos_accepted:
            raise HTTPException(status_code=422, detail="You must accept the Terms of Service and Privacy Policy.")
        try:
            email_raw, email_canonical = normalize_email(raw_email)
            phone_e164 = normalize_phone_e164(country_code, phone_national)
            pw_hash = hash_password(password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        if not self.store.check_and_increment_rate_limit(f"signup_req:ip:{ip}", limit=20, window_seconds=600):
            raise HTTPException(status_code=429, detail="Too many signup requests. Please try again later.")
        if not self.store.check_and_increment_rate_limit(f"signup_req:email:{email_canonical}", limit=5, window_seconds=600):
            raise HTTPException(status_code=429, detail="Too many signup requests. Please try again later.")

        now = _utcnow()
        existing_user = self.store.get_user_by_email(email_canonical)
        if existing_user and existing_user.get("deleted_at") is None:
            # Anti-enumeration: identical response & work floor without creating OTP or overwriting credentials
            _ = hash_secret(f"{email_canonical}:{generate_otp()}")
            log_auth_event("signup_blocked_existing_account", email=email_canonical, ip=ip)
        else:
            existing_tok = self.store.latest_active_token(email_canonical, "signup_otp")
            cooldown_hit = False
            if existing_tok:
                created = _as_aware(existing_tok.get("created_at"))
                if created and (now - created).total_seconds() < RESEND_COOLDOWN_SECONDS:
                    cooldown_hit = True

            if not cooldown_hit:
                otp = generate_otp()
                tok_doc = {
                    "_id": f"tok_{uuid.uuid4().hex[:16]}",
                    "kind": "signup_otp",
                    "email_canonical": email_canonical,
                    "token_hash": hash_secret(f"{email_canonical}:{otp}"),
                    "pending_signup": {
                        "full_name": full_name.strip(),
                        "email_raw": email_raw,
                        "phone_e164": phone_e164,
                        "password_hash": pw_hash,
                        "consent_version": CONSENT_VERSION,
                        "marketing_opt_in": bool(marketing_opt_in),
                    },
                    "attempts": 0,
                    "max_attempts": 5,
                    "created_at": now,
                    "expires_at": now + timedelta(minutes=OTP_TTL_MINUTES),
                    "used_at": None,
                }
                self.store.create_auth_token(tok_doc)
                self.mailer.send_otp(email_raw, otp, ttl_minutes=OTP_TTL_MINUTES)
                log_auth_event("signup_otp_sent", email=email_canonical, ip=ip)
            else:
                _ = hash_secret(f"{email_canonical}:{generate_otp()}")
                log_auth_event("signup_otp_cooldown", email=email_canonical, ip=ip)

        elapsed = time.monotonic() - started
        if elapsed < 0.08:
            time.sleep(0.08 - elapsed)

        return {
            "message": "If that email is valid, a 6-digit verification code has been sent to your email.",
            "email_masked": mask_email(email_raw),
            "expires_in_seconds": OTP_TTL_MINUTES * 60,
            "cooldown_seconds": RESEND_COOLDOWN_SECONDS,
            "remaining_attempts": 5,
        }

    def signup_verify_otp(self, raw_email: str, otp: str, ip: str) -> dict[str, Any]:
        try:
            email_raw, email_canonical = normalize_email(raw_email)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        if not self.store.check_and_increment_rate_limit(f"signup_ver:ip:{ip}", limit=25, window_seconds=600):
            raise HTTPException(status_code=429, detail="Too many verification attempts. Please try again later.")
        if not self.store.check_and_increment_rate_limit(f"signup_ver:email:{email_canonical}", limit=10, window_seconds=600):
            raise HTTPException(status_code=429, detail="Too many verification attempts. Please request a new code.")

        existing_user = self.store.get_user_by_email(email_canonical)
        if existing_user and existing_user.get("deleted_at") is None:
            raise HTTPException(status_code=409, detail="An account with this email already exists. Please sign in.")

        token_hash = hash_secret(f"{email_canonical}:{otp}")
        redeemed = self.store.redeem_token_atomic(email_canonical, "signup_otp", token_hash)
        if not redeemed:
            rem = self.store.record_failed_otp_attempt(email_canonical, "signup_otp")
            log_auth_event("signup_otp_failed", email=email_canonical, ip=ip, detail=f"remaining={rem}")
            raise HTTPException(status_code=401, detail=f"Invalid or expired verification code. {rem} attempts remaining.")

        pending = redeemed.get("pending_signup") or {}
        user = self.store.upsert_verified_user(
            email_raw=pending.get("email_raw", email_raw),
            email_canonical=email_canonical,
            consent_version=pending.get("consent_version", CONSENT_VERSION),
            marketing_opt_in=bool(pending.get("marketing_opt_in", False)),
            full_name=pending.get("full_name"),
            phone_e164=pending.get("phone_e164"),
            password_hash=pending.get("password_hash"),
        )
        session_info = self._issue_new_session(user["_id"], email_canonical)
        log_auth_event("signup_verified", email=email_canonical, ip=ip)
        return {
            "user": {
                "user_id": user["_id"],
                "full_name": user.get("full_name", ""),
                "email": user["email_raw"],
                "email_masked": mask_email(user["email_raw"]),
                "phone_e164": user.get("phone_e164", ""),
                "email_verified": True,
                "consent_version": user.get("consent_version", CONSENT_VERSION),
            },
            **session_info,
        }

    def _issue_new_session(self, user_id: str, email_canonical: str) -> dict[str, Any]:
        now = _utcnow()
        raw_session = generate_token(32)  # 256-bit CSPRNG
        raw_csrf = generate_token(24)
        idle_exp = now + timedelta(minutes=IDLE_TIMEOUT_MINUTES)
        abs_exp = now + timedelta(hours=ABSOLUTE_TIMEOUT_HOURS)
        self.store.create_session(
            {
                "_id": f"sess_{uuid.uuid4().hex[:16]}",
                "session_hash": hash_secret(raw_session),
                "csrf_hash": hash_secret(raw_csrf),
                "user_id": user_id,
                "email_canonical": email_canonical,
                "created_at": now,
                "last_seen_at": now,
                "idle_expires_at": idle_exp,
                "absolute_expires_at": abs_exp,
            }
        )
        return {
            "raw_session": raw_session,
            "csrf_token": raw_csrf,
            "idle_expires_at": idle_exp.isoformat(),
            "absolute_expires_at": abs_exp.isoformat(),
        }

    def validate_session(self, raw_session: Optional[str]) -> tuple[dict[str, Any], dict[str, Any]]:
        if not raw_session:
            raise HTTPException(status_code=401, detail="Authentication required.")
        s_hash = hash_secret(raw_session)
        sess = self.store.get_session(s_hash)
        if not sess:
            raise HTTPException(status_code=401, detail="Invalid or expired session.")

        now = _utcnow()
        idle_exp = _as_aware(sess.get("idle_expires_at"))
        abs_exp = _as_aware(sess.get("absolute_expires_at"))
        if not idle_exp or not abs_exp or now >= idle_exp or now >= abs_exp:
            self.store.delete_session(s_hash)
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")

        user = self.store.get_user_by_id(sess["user_id"])
        if not user or user.get("deleted_at") is not None:
            self.store.delete_session(s_hash)
            raise HTTPException(status_code=401, detail="Account unavailable.")

        new_idle = min(abs_exp, now + timedelta(minutes=IDLE_TIMEOUT_MINUTES))
        self.store.touch_session(s_hash, now, new_idle)
        sess["last_seen_at"] = now
        sess["idle_expires_at"] = new_idle
        return user, sess

    def verify_csrf(self, sess: dict[str, Any], csrf_header: Optional[str], csrf_cookie: Optional[str]) -> None:
        if not csrf_header or not csrf_cookie:
            raise HTTPException(status_code=403, detail="Missing CSRF token.")
        if not constant_time_equals(csrf_header, csrf_cookie):
            raise HTTPException(status_code=403, detail="CSRF token mismatch.")
        if not constant_time_equals(hash_secret(csrf_header), sess.get("csrf_hash", "")):
            raise HTTPException(status_code=403, detail="Invalid CSRF token.")

    def logout(self, raw_session: Optional[str], ip: str) -> None:
        if raw_session:
            s_hash = hash_secret(raw_session)
            sess = self.store.get_session(s_hash)
            self.store.delete_session(s_hash)
            if sess:
                log_auth_event("logout", email=sess.get("email_canonical", ""), ip=ip)

    def logout_all(self, user: dict[str, Any], ip: str) -> int:
        count = self.store.delete_all_user_sessions(user["_id"])
        log_auth_event("logout_all", email=user.get("email_canonical", ""), ip=ip, detail=f"sessions_revoked={count}")
        return count

    def request_email_change(self, user: dict[str, Any], sess: dict[str, Any], new_email: str, ip: str) -> dict[str, Any]:
        now = _utcnow()
        created_at = _as_aware(sess.get("created_at"))
        if not created_at or (now - created_at) > timedelta(minutes=REAUTH_WINDOW_MINUTES):
            raise HTTPException(status_code=403, detail="Fresh re-authentication required before changing email.")

        if not self.store.check_and_increment_rate_limit(f"email_chg:user:{user['_id']}", limit=3, window_seconds=3600):
            raise HTTPException(status_code=429, detail="Too many email change requests.")

        try:
            new_raw, new_canonical = normalize_email(new_email)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        if new_canonical == user["email_canonical"]:
            raise HTTPException(status_code=400, detail="New email must differ from current email.")

        token = generate_token(32)
        self.store.create_auth_token(
            {
                "_id": f"tok_{uuid.uuid4().hex[:16]}",
                "kind": "email_change",
                "email_canonical": user["email_canonical"],
                "user_id": user["_id"],
                "target_email_raw": new_raw,
                "target_email_canonical": new_canonical,
                "token_hash": hash_secret(token),
                "attempts": 0,
                "max_attempts": 3,
                "created_at": now,
                "expires_at": now + timedelta(minutes=EMAIL_CHANGE_TTL_MINUTES),
                "used_at": None,
            }
        )
        # Dual notification: alert old email + verify new email
        self.mailer.send_email_change_alert(user["email_raw"], mask_email(new_raw))
        self.mailer.send_email_change_verification(new_raw, token, ttl_minutes=EMAIL_CHANGE_TTL_MINUTES)
        log_auth_event("email_change_requested", email=user["email_canonical"], ip=ip)
        return {"message": "Confirmation sent to the new email and security alert sent to your current email."}

    def confirm_email_change(self, user: dict[str, Any], raw_session: str, token: str, ip: str) -> dict[str, Any]:
        tok = self.store.redeem_by_hash_atomic("email_change", hash_secret(token), user_id=user["_id"])
        if not tok or tok.get("user_id") != user["_id"]:
            raise HTTPException(status_code=400, detail="Invalid or expired email change token.")

        new_raw = tok["target_email_raw"]
        new_canonical = tok["target_email_canonical"]
        existing = self.store.get_user_by_email(new_canonical)
        if existing and existing["_id"] != user["_id"]:
            raise HTTPException(status_code=409, detail="Target email is already in use.")

        if not self.store.update_user_email(user["_id"], new_raw, new_canonical):
            raise HTTPException(status_code=409, detail="Could not update email address.")

        # Rotate session ID and revoke all other sessions after email change
        self.store.delete_all_user_sessions(user["_id"])
        new_sess = self._issue_new_session(user["_id"], new_canonical)
        log_auth_event("email_change_confirmed", email=new_canonical, ip=ip)
        return {"email": new_raw, "email_masked": mask_email(new_raw), **new_sess}

    def delete_account(self, user: dict[str, Any], sess: dict[str, Any], ip: str) -> None:
        now = _utcnow()
        created_at = _as_aware(sess.get("created_at"))
        if not created_at or (now - created_at) > timedelta(minutes=REAUTH_WINDOW_MINUTES):
            raise HTTPException(status_code=403, detail="Fresh re-authentication required before deleting account.")
        try:
            self.store.delete_user_and_sessions(user["_id"], email_canonical=user.get("email_canonical"))
        except PyMongoError:
            raise HTTPException(status_code=503, detail="Database unavailable; account deletion aborted.")
        log_auth_event("account_deleted", email=user.get("email_canonical", ""), ip=ip)
