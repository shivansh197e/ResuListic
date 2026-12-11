"""MongoDB auth collections, indexes, and atomic operations with resilient Atlas fallback."""

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None or not isinstance(dt, datetime):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def ensure_auth_indexes(db) -> bool:
    """Create unique, lookup, and TTL indexes on users, sessions, auth_tokens, rate_limits."""
    try:
        db.users.create_index([("email_canonical", ASCENDING)], unique=True, name="uniq_email_canonical")
        db.sessions.create_index([("session_hash", ASCENDING)], unique=True, name="uniq_session_hash")
        db.sessions.create_index([("user_id", ASCENDING)], name="idx_sessions_user_id")
        db.sessions.create_index([("absolute_expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_sessions_abs")
        db.auth_tokens.create_index(
            [("email_canonical", ASCENDING), ("kind", ASCENDING), ("token_hash", ASCENDING)],
            name="idx_auth_token_lookup",
        )
        db.auth_tokens.create_index([("token_hash", ASCENDING)], name="idx_auth_token_hash")
        db.auth_tokens.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_auth_tokens")
        db.rate_limits.create_index([("key", ASCENDING)], unique=True, name="uniq_rate_limit_key")
        db.rate_limits.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_rate_limits")
        return True
    except PyMongoError:
        return False


class AuthStore:
    """
    Single-source-of-truth PyMongo store for users, sessions, auth_tokens, and rate_limits.
    Falls back to a thread-safe in-memory mirror ONLY if MongoDB Atlas is unreachable.
    """

    def __init__(self, db) -> None:
        self.db = db
        self._lock = threading.RLock()
        self._mem_users: dict[str, dict[str, Any]] = {}
        self._mem_sessions: dict[str, dict[str, Any]] = {}
        self._mem_tokens: list[dict[str, Any]] = []
        self._mem_limits: dict[str, dict[str, Any]] = {}
        self._indexes_ensured = False
        self._db_backoff_until = 0.0

    def _check_db(self) -> None:
        if self.db is None:
            raise PyMongoError("Database connection unavailable")
        if time.monotonic() < self._db_backoff_until:
            raise PyMongoError("MongoDB circuit breaker active")

    def _trip_db(self) -> None:
        self._db_backoff_until = time.monotonic() + 30.0

    def _ensure_indexes(self) -> None:
        self._check_db()
        if not self._indexes_ensured:
            self._indexes_ensured = ensure_auth_indexes(self.db)
            if not self._indexes_ensured:
                self._trip_db()
                raise PyMongoError("MongoDB index creation failed")

    # ── Rate Limits ──────────────────────────────────────────────
    def check_and_increment_rate_limit(self, key: str, limit: int, window_seconds: int) -> bool:
        """Returns True if allowed, False if rate limit exceeded."""
        now = _utcnow()
        expires_at = now + timedelta(seconds=window_seconds)
        try:
            self._ensure_indexes()
            # Atomically increment if an active window exists below the limit
            inc_doc = self.db.rate_limits.find_one_and_update(
                {"key": key, "expires_at": {"$gt": now}, "count": {"$lt": limit}},
                {"$inc": {"count": 1}},
                return_document=ReturnDocument.AFTER,
            )
            if inc_doc is not None:
                return True

            doc = self.db.rate_limits.find_one({"key": key})
            exp = _as_aware(doc.get("expires_at")) if doc else None
            if not doc or not exp or exp <= now:
                self.db.rate_limits.find_one_and_update(
                    {"key": key},
                    {"$set": {"key": key, "count": 1, "window_start": now, "expires_at": expires_at}},
                    upsert=True,
                    return_document=ReturnDocument.AFTER,
                )
                return True
            return False
        except PyMongoError:
            self._trip_db()
            with self._lock:
                doc = self._mem_limits.get(key)
                exp = _as_aware(doc.get("expires_at")) if doc else None
                if not doc or not exp or exp <= now:
                    self._mem_limits[key] = {"key": key, "count": 1, "window_start": now, "expires_at": expires_at}
                    return True
                if doc["count"] >= limit:
                    return False
                doc["count"] += 1
                return True

    # ── Auth Tokens (OTP & Email Change) ─────────────────────────
    def latest_active_token(self, email_canonical: str, kind: str) -> Optional[dict[str, Any]]:
        now = _utcnow()
        try:
            self._check_db()
            return self.db.auth_tokens.find_one(
                {"email_canonical": email_canonical, "kind": kind, "used_at": None, "expires_at": {"$gt": now}},
                sort=[("created_at", -1)],
            )
        except PyMongoError:
            self._trip_db()
            with self._lock:
                matches = [
                    t for t in self._mem_tokens
                    if t["email_canonical"] == email_canonical
                    and t["kind"] == kind
                    and t["used_at"] is None
                    and t["expires_at"] > now
                ]
                return max(matches, key=lambda x: x["created_at"]) if matches else None

    def create_auth_token(self, doc: dict[str, Any]) -> None:
        try:
            self._ensure_indexes()
            # Invalidate prior unused tokens of same (email_canonical, kind)
            self.db.auth_tokens.update_many(
                {"email_canonical": doc["email_canonical"], "kind": doc["kind"], "used_at": None},
                {"$set": {"used_at": _utcnow()}},
            )
            self.db.auth_tokens.insert_one(doc)
        except PyMongoError:
            self._trip_db()
            with self._lock:
                now = _utcnow()
                for t in self._mem_tokens:
                    if t["email_canonical"] == doc["email_canonical"] and t["kind"] == doc["kind"] and t["used_at"] is None:
                        t["used_at"] = now
                self._mem_tokens.append(dict(doc))

    def redeem_token_atomic(self, email_canonical: str, kind: str, token_hash: str) -> Optional[dict[str, Any]]:
        """Atomically redeem a single-use token via findOneAndUpdate."""
        now = _utcnow()
        try:
            self._check_db()
            return self.db.auth_tokens.find_one_and_update(
                {
                    "email_canonical": email_canonical,
                    "kind": kind,
                    "token_hash": token_hash,
                    "used_at": None,
                    "expires_at": {"$gt": now},
                },
                {"$set": {"used_at": now}},
                return_document=ReturnDocument.AFTER,
            )
        except PyMongoError:
            self._trip_db()
            with self._lock:
                for t in self._mem_tokens:
                    if (
                        t["email_canonical"] == email_canonical
                        and t["kind"] == kind
                        and t["token_hash"] == token_hash
                        and t["used_at"] is None
                        and t["expires_at"] > now
                    ):
                        t["used_at"] = now
                        return dict(t)
                return None

    def redeem_by_hash_atomic(
        self, kind: str, token_hash: str, user_id: Optional[str] = None
    ) -> Optional[dict[str, Any]]:
        """Atomically redeem a token by kind + token_hash (e.g. email-change token)."""
        now = _utcnow()
        query: dict[str, Any] = {"kind": kind, "token_hash": token_hash, "used_at": None, "expires_at": {"$gt": now}}
        if user_id is not None:
            query["user_id"] = user_id
        try:
            self._check_db()
            return self.db.auth_tokens.find_one_and_update(
                query,
                {"$set": {"used_at": now}},
                return_document=ReturnDocument.AFTER,
            )
        except PyMongoError:
            self._trip_db()
            with self._lock:
                for t in self._mem_tokens:
                    if (
                        t["kind"] == kind
                        and t["token_hash"] == token_hash
                        and t["used_at"] is None
                        and t["expires_at"] > now
                        and (user_id is None or t.get("user_id") == user_id)
                    ):
                        t["used_at"] = now
                        return dict(t)
                return None

    def record_failed_otp_attempt(self, email_canonical: str, kind: str) -> int:
        """Increment failed attempts on latest active token, invalidate at >= 5, and return remaining attempts."""
        now = _utcnow()
        try:
            self._check_db()
            doc = self.db.auth_tokens.find_one_and_update(
                {"email_canonical": email_canonical, "kind": kind, "used_at": None, "expires_at": {"$gt": now}},
                {"$inc": {"attempts": 1}},
                sort=[("created_at", -1)],
                return_document=ReturnDocument.AFTER,
            )
            if not doc:
                return 0
            max_att = int(doc.get("max_attempts", 5))
            att = int(doc.get("attempts", 0))
            if att >= max_att:
                self.db.auth_tokens.update_one({"_id": doc["_id"]}, {"$set": {"used_at": now}})
            return max(0, max_att - att)
        except PyMongoError:
            self._trip_db()
            with self._lock:
                active = [
                    t for t in self._mem_tokens
                    if t["email_canonical"] == email_canonical and t["kind"] == kind and t["used_at"] is None and t["expires_at"] > now
                ]
                if active:
                    t = max(active, key=lambda x: x["created_at"])
                    max_att = int(t.get("max_attempts", 5))
                    t["attempts"] = int(t.get("attempts", 0)) + 1
                    if t["attempts"] >= max_att:
                        t["used_at"] = now
                    return max(0, max_att - t["attempts"])
                return 0

    # ── Users ────────────────────────────────────────────────────
    def get_user_by_email(self, email_canonical: str) -> Optional[dict[str, Any]]:
        try:
            self._check_db()
            return self.db.users.find_one({"email_canonical": email_canonical})
        except PyMongoError:
            self._trip_db()
            with self._lock:
                return self._mem_users.get(email_canonical)

    def get_user_by_id(self, user_id: str) -> Optional[dict[str, Any]]:
        try:
            self._check_db()
            return self.db.users.find_one({"_id": user_id})
        except PyMongoError:
            self._trip_db()
            with self._lock:
                for u in self._mem_users.values():
                    if u["_id"] == user_id:
                        return u
                return None

    def upsert_verified_user(
        self,
        email_raw: str,
        email_canonical: str,
        consent_version: str,
        marketing_opt_in: bool,
        full_name: Optional[str] = None,
        phone_e164: Optional[str] = None,
        password_hash: Optional[str] = None,
    ) -> dict[str, Any]:
        now = _utcnow()
        new_id = f"usr_{uuid.uuid4().hex[:12]}"
        try:
            self._ensure_indexes()
            existing = self.db.users.find_one({"email_canonical": email_canonical})
            if existing:
                is_active = existing.get("deleted_at") is None
                updates = {
                    "email_raw": email_raw,
                    "email_verified_at": existing.get("email_verified_at") or now,
                    "updated_at": now,
                    "deleted_at": None,
                }
                # Never overwrite an active account's credentials or profile fields
                if not is_active:
                    if full_name:
                        updates["full_name"] = full_name
                    if phone_e164:
                        updates["phone_e164"] = phone_e164
                    if password_hash:
                        updates["password_hash"] = password_hash
                    if full_name or phone_e164:
                        updates["consent_version"] = consent_version
                        updates["consented_at"] = now
                        updates["marketing_opt_in"] = bool(marketing_opt_in)
                self.db.users.update_one({"_id": existing["_id"]}, {"$set": updates})
                return self.db.users.find_one({"_id": existing["_id"]})
            doc = {
                "_id": new_id,
                "full_name": full_name or "",
                "email_raw": email_raw,
                "email_canonical": email_canonical,
                "phone_e164": phone_e164 or "",
                "password_hash": password_hash or "",
                "email_verified_at": now,
                "created_at": now,
                "updated_at": now,
                "deleted_at": None,
                "consent_version": consent_version,
                "consented_at": now,
                "marketing_opt_in": bool(marketing_opt_in),
                "mfa_methods": {"passkeys": [], "totp_enabled": False},
            }
            try:
                self.db.users.insert_one(doc)
                return doc
            except DuplicateKeyError:
                return self.db.users.find_one({"email_canonical": email_canonical})
        except PyMongoError:
            self._trip_db()
            with self._lock:
                existing = self._mem_users.get(email_canonical)
                if existing:
                    is_active = existing.get("deleted_at") is None
                    existing["email_raw"] = email_raw
                    existing["email_verified_at"] = existing.get("email_verified_at") or now
                    existing["updated_at"] = now
                    existing["deleted_at"] = None
                    # Never overwrite an active account's credentials or profile fields
                    if not is_active:
                        if full_name:
                            existing["full_name"] = full_name
                        if phone_e164:
                            existing["phone_e164"] = phone_e164
                        if password_hash:
                            existing["password_hash"] = password_hash
                        if full_name or phone_e164:
                            existing["consent_version"] = consent_version
                            existing["consented_at"] = now
                            existing["marketing_opt_in"] = bool(marketing_opt_in)
                    return dict(existing)
                doc = {
                    "_id": new_id,
                    "full_name": full_name or "",
                    "email_raw": email_raw,
                    "email_canonical": email_canonical,
                    "phone_e164": phone_e164 or "",
                    "password_hash": password_hash or "",
                    "email_verified_at": now,
                    "created_at": now,
                    "updated_at": now,
                    "deleted_at": None,
                    "consent_version": consent_version,
                    "consented_at": now,
                    "marketing_opt_in": bool(marketing_opt_in),
                    "mfa_methods": {"passkeys": [], "totp_enabled": False},
                }
                self._mem_users[email_canonical] = doc
                return dict(doc)

    def update_user_email(self, user_id: str, new_raw: str, new_canonical: str) -> bool:
        now = _utcnow()
        try:
            self._check_db()
            res = self.db.users.update_one(
                {"_id": user_id},
                {"$set": {"email_raw": new_raw, "email_canonical": new_canonical, "email_verified_at": now, "updated_at": now}},
            )
            return res.matched_count > 0
        except DuplicateKeyError:
            return False
        except PyMongoError:
            self._trip_db()
            with self._lock:
                if new_canonical in self._mem_users and self._mem_users[new_canonical]["_id"] != user_id:
                    return False
                old_key = next((k for k, v in self._mem_users.items() if v["_id"] == user_id), None)
                if old_key is None:
                    return False
                u = self._mem_users.pop(old_key)
                u.update({"email_raw": new_raw, "email_canonical": new_canonical, "email_verified_at": now, "updated_at": now})
                self._mem_users[new_canonical] = u
                return True

    def delete_user_and_sessions(self, user_id: str, email_canonical: Optional[str] = None) -> None:
        now = _utcnow()
        anon = f"deleted_{uuid.uuid4().hex[:12]}@deleted.invalid"
        try:
            self._check_db()
            if not email_canonical:
                existing_doc = self.db.users.find_one({"_id": user_id})
                if existing_doc:
                    email_canonical = existing_doc.get("email_canonical")
            token_or: list[dict[str, Any]] = [{"user_id": user_id}]
            if email_canonical:
                token_or.append({"email_canonical": email_canonical})
            self.db.auth_tokens.delete_many({"$or": token_or})
            self.db.resumes.delete_many({"_id": user_id})
            self.db.test_sessions.delete_many({"$or": [{"user_id": user_id}, {"frontend_payload.user_id": user_id}]})
            self.db.test_submissions.delete_many({"user_id": user_id})
            self.db.submissions.delete_many({"user_id": user_id})
            self.db.user_test_state.delete_many({"$or": [{"_id.user_id": user_id}, {"user_id": user_id}]})
            self.db.users.update_one(
                {"_id": user_id},
                {
                    "$set": {
                        "email_raw": anon,
                        "email_canonical": anon,
                        "full_name": "",
                        "phone_e164": "",
                        "password_hash": "",
                        "mfa_methods": {"passkeys": [], "totp_enabled": False},
                        "marketing_opt_in": False,
                        "deleted_at": now,
                        "updated_at": now,
                    }
                },
            )
            self.db.sessions.delete_many({"user_id": user_id})
        except PyMongoError:
            self._trip_db()
            raise

        with self._lock:
            for sh in [k for k, v in self._mem_sessions.items() if v.get("user_id") == user_id]:
                self._mem_sessions.pop(sh, None)
            self._mem_tokens = [
                t for t in self._mem_tokens
                if t.get("user_id") != user_id
                and (not email_canonical or t.get("email_canonical") != email_canonical)
            ]
            old_key = next((k for k, v in self._mem_users.items() if v.get("_id") == user_id), None)
            if old_key is not None:
                u = self._mem_users.pop(old_key)
                u.update(
                    {
                        "email_raw": anon,
                        "email_canonical": anon,
                        "full_name": "",
                        "phone_e164": "",
                        "password_hash": "",
                        "mfa_methods": {"passkeys": [], "totp_enabled": False},
                        "marketing_opt_in": False,
                        "deleted_at": now,
                        "updated_at": now,
                    }
                )
                self._mem_users[anon] = u

    # ── Sessions ─────────────────────────────────────────────────
    def create_session(self, doc: dict[str, Any]) -> None:
        try:
            self._ensure_indexes()
            self.db.sessions.insert_one(doc)
        except PyMongoError:
            self._trip_db()
            with self._lock:
                self._mem_sessions[doc["session_hash"]] = dict(doc)

    def get_session(self, session_hash: str) -> Optional[dict[str, Any]]:
        try:
            self._check_db()
            return self.db.sessions.find_one({"session_hash": session_hash})
        except PyMongoError:
            self._trip_db()
            with self._lock:
                return self._mem_sessions.get(session_hash)

    def touch_session(self, session_hash: str, last_seen: datetime, idle_expires_at: datetime) -> None:
        try:
            self._check_db()
            self.db.sessions.update_one(
                {"session_hash": session_hash},
                {"$set": {"last_seen_at": last_seen, "idle_expires_at": idle_expires_at}},
            )
        except PyMongoError:
            self._trip_db()
            with self._lock:
                if session_hash in self._mem_sessions:
                    self._mem_sessions[session_hash]["last_seen_at"] = last_seen
                    self._mem_sessions[session_hash]["idle_expires_at"] = idle_expires_at

    def delete_session(self, session_hash: str) -> None:
        try:
            self._check_db()
            self.db.sessions.delete_one({"session_hash": session_hash})
        except PyMongoError:
            self._trip_db()
        finally:
            with self._lock:
                self._mem_sessions.pop(session_hash, None)

    def delete_all_user_sessions(self, user_id: str) -> int:
        db_deleted: Optional[int] = None
        try:
            self._check_db()
            res = self.db.sessions.delete_many({"user_id": user_id})
            db_deleted = int(res.deleted_count)
        except PyMongoError:
            self._trip_db()
        with self._lock:
            keys = [k for k, v in self._mem_sessions.items() if v.get("user_id") == user_id]
            for k in keys:
                self._mem_sessions.pop(k, None)
        return db_deleted if db_deleted is not None else len(keys)
