"""Regression tests for Gate 2 empirical auth/DPDP findings."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from auth.db import AuthStore
from auth.mailer import EmailProvider
from auth.security import hash_secret
from auth.service import AuthService
from tests.conftest import InMemoryDatabase


def test_auth_store_db_none_fails_closed_without_attribute_error():
    """When AuthStore.db is None, session validation falls back to RAM and delete_account fails closed with 503."""
    mem_db = InMemoryDatabase()
    store = AuthStore(mem_db)
    svc = AuthService(store, EmailProvider())

    user = store.upsert_verified_user("dbnone@example.com", "dbnone@example.com", "v1", False)
    sess_info = svc._issue_new_session(user["_id"], "dbnone@example.com")
    raw_sess = sess_info["raw_session"]
    s_hash = hash_secret(raw_sess)

    # Mirror session + user into RAM caches as happens during transient outage
    store._mem_sessions[s_hash] = dict(mem_db.sessions.find_one({"session_hash": s_hash}))
    store._mem_users[user["email_canonical"]] = dict(user)

    store.db = None

    # Session validation must fall back to _mem_sessions instead of raising AttributeError
    val_user, val_sess = svc.validate_session(raw_sess)
    assert val_user["_id"] == user["_id"]

    # DPDP account deletion must fail closed with HTTP 503 instead of AttributeError
    with pytest.raises(HTTPException) as exc_info:
        svc.delete_account(val_user, val_sess, "127.0.0.1")
    assert exc_info.value.status_code == 503


def test_delete_all_user_sessions_clears_mem_sessions_even_when_db_succeeds():
    """Revoking all user sessions (e.g. confirm_email_change / logout_all) must scrub _mem_sessions too."""
    mem_db = InMemoryDatabase()
    store = AuthStore(mem_db)
    svc = AuthService(store, EmailProvider())

    user = store.upsert_verified_user("memsess@example.com", "memsess@example.com", "v1", False)
    now = datetime.now(timezone.utc)
    stale_hash = hash_secret("stale_outage_session")
    store._mem_sessions[stale_hash] = {
        "_id": "sess_mem_stale",
        "session_hash": stale_hash,
        "csrf_hash": hash_secret("stale_csrf"),
        "user_id": user["_id"],
        "email_canonical": user["email_canonical"],
        "created_at": now,
        "last_seen_at": now,
        "idle_expires_at": now + timedelta(minutes=30),
        "absolute_expires_at": now + timedelta(hours=8),
    }

    svc.logout_all(user, "127.0.0.1")
    assert stale_hash not in store._mem_sessions
