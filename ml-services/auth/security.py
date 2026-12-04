"""OWASP email hygiene, CSPRNG token/OTP generation, hashing, and masked logging."""

import hashlib
import hmac
import logging
import os
import secrets
import unicodedata
from typing import Tuple

import idna
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator

# OWASP Argon2id minimum: m=19456 (19 MiB), t=2, p=1
_ARGON2 = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_BREACHED_PASSWORDS = {
    "password", "12345678", "123456789", "1234567890", "qwerty123",
    "password123", "iloveyou", "admin123", "welcome1", "letmein123",
    "abc12345", "11111111", "00000000", "changeme", "passw0rd",
}
_DUMMY_ARGON2_HASH = _ARGON2.hash("ResuListic-Dummy-Timing-Equalizer-2026")

DEFAULT_AUTH_SECRET = "resulistic-dev-auth-pepper-change-in-prod"
AUTH_SECRET = os.getenv("AUTH_SECRET") or os.getenv("JWT_SECRET") or DEFAULT_AUTH_SECRET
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
    - NFC Unicode normalization
    - IDN domain -> Punycode ASCII + lowercase
    - Preserves local-part dots without silent provider-specific stripping
    """
    if not isinstance(raw_email, str):
        raise ValueError("Email must be a primitive string.")
    cleaned = unicodedata.normalize("NFC", raw_email).strip()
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


def hash_password(password: str) -> str:
    """Validate against breached passwords and hash with OWASP Argon2id."""
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters.")
    if password.strip().lower() in _BREACHED_PASSWORDS:
        raise ValueError("This password is too common or breached. Choose a stronger password.")
    return _ARGON2.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Constant-time Argon2id verification; runs dummy hash if hash is missing."""
    if not password_hash:
        try:
            _ARGON2.verify(_DUMMY_ARGON2_HASH, password)
        except Exception:
            pass
        return False
    try:
        return _ARGON2.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def normalize_phone_e164(country_code: str, national_number: str) -> str:
    """Normalize country calling code + national number to E.164 string."""
    if not isinstance(country_code, str) or not isinstance(national_number, str):
        raise ValueError("Phone fields must be primitive strings.")
    cc_digits = "".join(ch for ch in country_code if ch.isdigit())
    if not cc_digits or len(cc_digits) > 3 or cc_digits.startswith("0"):
        raise ValueError("Invalid country calling code.")
    nat_digits = "".join(ch for ch in national_number if ch.isdigit())
    # Drop leading domestic trunk '0' (e.g. 09876543210 -> 9876543210)
    nat_digits = nat_digits.lstrip("0")
    if cc_digits == "91":
        if len(nat_digits) != 10 or nat_digits[0] not in "6789":
            raise ValueError("Enter a valid 10-digit Indian mobile number starting with 6-9.")
    else:
        total_len = len(cc_digits) + len(nat_digits)
        if not nat_digits or total_len < 7 or total_len > 15:
            raise ValueError("Enter a valid phone number (7 to 15 E.164 digits).")
    return f"+{cc_digits}{nat_digits}"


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


class SignupRequestOTPIn(_StrictModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    country_code: str = Field(default="+91", min_length=1, max_length=6)
    phone_national: str = Field(..., min_length=5, max_length=24)
    tos_accepted: bool
    marketing_opt_in: bool = False

    @field_validator("full_name", "email", "password", "country_code", "phone_national", mode="before")
    @classmethod
    def _reject_non_str(cls, v):
        if not isinstance(v, str):
            raise ValueError("field must be a string")
        return v

    @field_validator("full_name")
    @classmethod
    def _trim_name(cls, v: str) -> str:
        t = v.strip()
        if len(t) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return t


class LoginPasswordIn(_StrictModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    marketing_opt_in: bool = False

    @field_validator("email", "password", mode="before")
    @classmethod
    def _reject_non_str(cls, v):
        if not isinstance(v, str):
            raise ValueError("field must be a string")
        return v


class SignupVerifyOTPIn(_StrictModel):
    email: str = Field(..., min_length=3, max_length=254)
    otp: str = Field(..., min_length=6, max_length=6)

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
