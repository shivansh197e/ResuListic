"""OWASP email hygiene, CSPRNG token/OTP generation, hashing, and masked logging."""

import hashlib
import hmac
import logging
import os
import secrets
import unicodedata
from typing import Tuple

import idna
from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator

AUTH_SECRET = os.getenv("AUTH_SECRET") or os.getenv("JWT_SECRET") or "resulistic-dev-auth-pepper-change-in-prod"
CONSENT_VERSION = "2026-11-v1"

auth_logger = logging.getLogger("resulistic.auth")
if not auth_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s [AUTH] %(levelname)s %(message)s"))
    auth_logger.addHandler(_handler)
auth_logger.setLevel(logging.INFO)


def mask_email(email: str) -> str:
    """Mask email for logs (e.g. j***@example.com); never log raw addresses."""
    if not isinstance(email, str) or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[0] if local else "*"
    return f"{prefix}***@{domain}"


def log_auth_event(event: str, email: str = "", ip: str = "", detail: str = "") -> None:
    """Emit structured auth audit log without ever logging secrets, OTPs, or session IDs."""
    masked = mask_email(email) if email else "-"
    ip_s = ip or "-"
    msg = f"event={event} user={masked} ip={ip_s}"
    if detail:
        msg += f" detail={detail}"
    auth_logger.info(msg)


def normalize_email(raw_email: str) -> Tuple[str, str]:
    """
    Validate and normalize email per OWASP guidelines.
    Returns (email_raw, email_canonical).
    - NFKC Unicode normalization
    - IDN domain -> Punycode ASCII + lowercase
    - Preserves local-part case/dots without silent provider-specific stripping
    """
    if not isinstance(raw_email, str):
        raise ValueError("Email must be a primitive string.")
    cleaned = unicodedata.normalize("NFKC", raw_email).strip()
    if not cleaned or len(cleaned) > 254:
        raise ValueError("Invalid email length.")
    try:
        info = validate_email(cleaned, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ValueError(f"Invalid email format: {exc}") from exc

    local_part = info.local_part
    domain_raw = info.domain
    try:
        domain_ascii = idna.encode(domain_raw, uts46=True).decode("ascii").lower()
    except idna.IDNAError:
        domain_ascii = domain_raw.lower()

    canonical = f"{local_part.lower()}@{domain_ascii}"
    return cleaned, canonical


def generate_otp() -> str:
    """Generate a cryptographically random 6-digit OTP."""
    return f"{secrets.randbelow(1_000_000):06d}"


def generate_token(nbytes: int = 32) -> str:
    """Generate a CSPRNG URL-safe token (>= 256 bits entropy by default)."""
    return secrets.token_urlsafe(nbytes)


def hash_secret(value: str) -> str:
    """Hash OTP, auth token, or session ID with SHA-256 + server pepper."""
    if not isinstance(value, str) or not value:
        raise ValueError("Secret value must be a non-empty string.")
    return hmac.new(AUTH_SECRET.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RequestOTPIn(_StrictModel):
    email: str = Field(..., min_length=3, max_length=254)
    marketing_opt_in: bool = False
    consent_accepted: bool = True

    @field_validator("email", mode="before")
    @classmethod
    def _reject_non_str(cls, v):
        if not isinstance(v, str):
            raise ValueError("email must be a string")
        return v


class VerifyOTPIn(_StrictModel):
    email: str = Field(..., min_length=3, max_length=254)
    otp: str = Field(..., min_length=6, max_length=6)
    marketing_opt_in: bool = False

    @field_validator("email", "otp", mode="before")
    @classmethod
    def _reject_non_str(cls, v):
        if not isinstance(v, str):
            raise ValueError("field must be a string")
        return v

    @field_validator("otp")
    @classmethod
    def _digits_only(cls, v: str) -> str:
        if not v.isdigit():
            raise ValueError("otp must be 6 digits")
        return v


class RequestEmailChangeIn(_StrictModel):
    new_email: str = Field(..., min_length=3, max_length=254)

    @field_validator("new_email", mode="before")
    @classmethod
    def _reject_non_str(cls, v):
        if not isinstance(v, str):
            raise ValueError("new_email must be a string")
        return v


class ConfirmEmailChangeIn(_StrictModel):
    token: str = Field(..., min_length=16, max_length=256)

    @field_validator("token", mode="before")
    @classmethod
    def _reject_non_str(cls, v):
        if not isinstance(v, str):
            raise ValueError("token must be a string")
        return v
