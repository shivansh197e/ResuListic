"""Comprehensive security & functional tests for Email + OTP Login Gateway and Sprint 1 DPDP/Session hardening."""

import io
import logging
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from pymongo.errors import PyMongoError

import main
from auth.security import auth_logger, hash_secret, mask_email, normalize_email, normalize_phone_e164


class AuthSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)

    def _clear_limits(self):
        main.auth_store._mem_limits.clear()
        main.auth_store.db.rate_limits.delete_many({})

    def _clear_tokens(self):
        main.auth_store._mem_tokens.clear()
        main.auth_store.db.auth_tokens.delete_many({})

    def test_1_nosql_injection_rejected(self):
        r1 = self.client.post("/api/auth/request-otp", json={"email": {"$ne": ""}})
        self.assertEqual(r1.status_code, 422)
        r2 = self.client.post("/api/auth/verify-otp", json={"email": "a@example.com", "otp": {"$gt": ""}})
        self.assertEqual(r2.status_code, 422)

    def test_2_email_canonicalization_and_unique_upsert(self):
        raw, can = normalize_email("John.Doe@MÜNCHEN.DE")
        self.assertTrue(can.endswith("@xn--mnchen-3ya.de"))
        self.assertIn("john.doe@", can)
        self.assertNotEqual(raw, "")
        _, can_nfc = normalize_email("re\u0301sume@Example.COM")
        self.assertEqual(can_nfc, "r\u00e9sume@example.com")

        u1 = main.auth_store.upsert_verified_user("User@Example.com", "user@example.com", "v1", False)
        u2 = main.auth_store.upsert_verified_user("user@EXAMPLE.COM", "user@example.com", "v1", False)
        self.assertEqual(u1["_id"], u2["_id"])

    def test_3_atomic_single_use_otp_and_attempt_lockout(self):
        self._clear_limits()
        email = "atomic_test@example.com"
        r = self.client.post("/api/auth/request-otp", json={"email": email})
        self.assertEqual(r.status_code, 200)
        otp = r.json()["dev_otp"]

        def _try():
            c = TestClient(main.app)
            return c.post("/api/auth/verify-otp", json={"email": email, "otp": otp}).status_code

        with ThreadPoolExecutor(max_workers=5) as ex:
            codes = list(ex.map(lambda _: _try(), range(5)))
        self.assertEqual(codes.count(200), 1, f"Expected exactly 1 success, got {codes}")
        self.assertEqual(codes.count(401), 4)

        self._clear_limits()
        self._clear_tokens()
        r2 = self.client.post("/api/auth/request-otp", json={"email": "lockout@example.com"})
        good_otp = r2.json()["dev_otp"]
        bad_otp = "000000" if good_otp != "000000" else "999999"
        for _ in range(5):
            resp = self.client.post("/api/auth/verify-otp", json={"email": "lockout@example.com", "otp": bad_otp})
            self.assertEqual(resp.status_code, 401)
        resp_good = self.client.post("/api/auth/verify-otp", json={"email": "lockout@example.com", "otp": good_otp})
        self.assertEqual(resp_good.status_code, 401)

    def test_4_session_regeneration_cookies_logout_and_timeouts(self):
        self._clear_limits()
        self._clear_tokens()
        c = TestClient(main.app)
        self.assertEqual(c.post("/api/start-test", json={"user_id": "u", "mode": "mock"}).status_code, 401)

        r1 = c.post("/api/auth/request-otp", json={"email": "sess@example.com"})
        v1 = c.post("/api/auth/verify-otp", json={"email": "sess@example.com", "otp": r1.json()["dev_otp"]})
        self.assertEqual(v1.status_code, 200)
        s1 = v1.cookies.get("resulistic_session")
        csrf1 = v1.cookies.get("resulistic_csrf")
        self.assertTrue(s1 and csrf1)
        set_cookie_hdr = v1.headers.get("set-cookie", "").lower()
        self.assertIn("httponly", set_cookie_hdr)
        self.assertIn("samesite=strict", set_cookie_hdr)

        self.assertEqual(c.post("/api/auth/logout").status_code, 403)
        self.assertEqual(c.get("/api/auth/me").status_code, 200)

        lo = c.post("/api/auth/logout", headers={"X-CSRF-Token": csrf1})
        self.assertEqual(lo.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 401)

        self._clear_tokens()
        r2 = c.post("/api/auth/request-otp", json={"email": "sess@example.com"})
        v2 = c.post("/api/auth/verify-otp", json={"email": "sess@example.com", "otp": r2.json()["dev_otp"]})
        s2 = v2.cookies.get("resulistic_session")
        self.assertNotEqual(s1, s2)
        s_hash = hash_secret(s2)
        past = datetime.now(timezone.utc) - timedelta(seconds=1)
        main.auth_store.db.sessions.update_one({"session_hash": s_hash}, {"$set": {"idle_expires_at": past}})
        if s_hash in main.auth_store._mem_sessions:
            main.auth_store._mem_sessions[s_hash]["idle_expires_at"] = past
        self.assertEqual(c.get("/api/auth/me").status_code, 401)

    def test_5_rate_limiting_and_anti_enumeration(self):
        self._clear_limits()
        self._clear_tokens()
        r_unknown = self.client.post("/api/auth/request-otp", json={"email": "unknown_user@example.com"})
        main.auth_store.upsert_verified_user("known_user@example.com", "known_user@example.com", "v1", False)
        r_known = self.client.post("/api/auth/request-otp", json={"email": "known_user@example.com"})
        self.assertEqual(r_unknown.status_code, r_known.status_code)
        self.assertEqual(r_unknown.json()["message"], r_known.json()["message"])

        self._clear_limits()
        for _ in range(5):
            self.assertEqual(self.client.post("/api/auth/request-otp", json={"email": "rl@example.com"}).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/request-otp", json={"email": "rl@example.com"}).status_code, 429)

    def test_6_email_change_dual_notification_and_reauth(self):
        self._clear_limits()
        self._clear_tokens()
        c = TestClient(main.app)
        r = c.post("/api/auth/request-otp", json={"email": "old_addr@example.com"})
        v = c.post("/api/auth/verify-otp", json={"email": "old_addr@example.com", "otp": r.json()["dev_otp"]})
        csrf = v.cookies.get("resulistic_csrf")

        chg = c.post("/api/auth/email-change/request", json={"new_email": "new_addr@example.com"}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(chg.status_code, 200)
        tok = main.auth_mailer.dev_preview_otps.get("new_addr@example.com")
        self.assertTrue(tok)

        conf = c.post("/api/auth/email-change/confirm", json={"token": tok}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["email"], "new_addr@example.com")

        csrf_new = conf.cookies.get("resulistic_csrf")
        del_r = c.delete("/api/auth/account", headers={"X-CSRF-Token": csrf_new})
        self.assertEqual(del_r.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 401)

    def test_7_log_redaction_no_raw_secrets_or_emails(self):
        self._clear_limits()
        self._clear_tokens()
        buf = io.StringIO()
        h = logging.StreamHandler(buf)
        auth_logger.addHandler(h)
        try:
            r = self.client.post("/api/auth/request-otp", json={"email": "secret_user@example.com"})
            otp = r.json()["dev_otp"]
            self.client.post("/api/auth/verify-otp", json={"email": "secret_user@example.com", "otp": otp})
        finally:
            auth_logger.removeHandler(h)
        logs = buf.getvalue()
        self.assertNotIn("secret_user@example.com", logs)
        self.assertNotIn(otp, logs)
        self.assertIn(mask_email("secret_user@example.com"), logs)

    def test_8_signup_e164_phone_mandatory_fields_and_consent(self):
        self._clear_limits()
        self._clear_tokens()
        self.assertEqual(normalize_phone_e164("+91", "098765-43210"), "+919876543210")
        self.assertEqual(normalize_phone_e164("+1", "(415) 555-2671"), "+14155552671")
        with self.assertRaises(ValueError):
            normalize_phone_e164("+91", "1234567890")

        bad_nosql = self.client.post("/api/auth/signup/request-otp", json={
            "full_name": {"$ne": ""}, "email": "su1@example.com", "password": "MyStr0ng!Passphrase", "country_code": "+91",
            "phone_national": "9876543210", "tos_accepted": True, "marketing_opt_in": False,
        })
        self.assertEqual(bad_nosql.status_code, 422)
        bad_tos = self.client.post("/api/auth/signup/request-otp", json={
            "full_name": "Aarav Sharma", "email": "su1@example.com", "password": "MyStr0ng!Passphrase", "country_code": "+91",
            "phone_national": "9876543210", "tos_accepted": False, "marketing_opt_in": False,
        })
        self.assertEqual(bad_tos.status_code, 422)

        c = TestClient(main.app)
        r = c.post("/api/auth/signup/request-otp", json={
            "full_name": "  Aarav Sharma  ", "email": "Aarav@EXAMPLE.com", "password": "MyStr0ng!Passphrase", "country_code": "+91",
            "phone_national": "098765 43210", "tos_accepted": True, "marketing_opt_in": False,
        })
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["expires_in_seconds"], 600)
        self.assertIsNone(main.auth_store.get_user_by_email("aarav@example.com"))
        otp = body["dev_otp"]

        v = c.post("/api/auth/signup/verify-otp", json={"email": "aarav@example.com", "otp": otp})
        self.assertEqual(v.status_code, 200)
        u = v.json()["user"]
        self.assertEqual(u["full_name"], "Aarav Sharma")
        self.assertEqual(u["phone_e164"], "+919876543210")
        self.assertIn("httponly", v.headers.get("set-cookie", "").lower())
        stored = main.auth_store.get_user_by_email("aarav@example.com")
        self.assertIsNotNone(stored["consented_at"])
        self.assertEqual(stored["marketing_opt_in"], False)

    def test_9_signup_otp_lockout_expiry_and_atomic_reuse(self):
        self._clear_limits()
        self._clear_tokens()
        c = TestClient(main.app)
        r = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Priya Nair", "email": "priya@example.com", "password": "Priya!LongPass2026", "country_code": "+91",
            "phone_national": "9811122233", "tos_accepted": True, "marketing_opt_in": True,
        })
        self.assertEqual(r.status_code, 200)
        otp = r.json()["dev_otp"]
        bad = "000000" if otp != "000000" else "999999"
        for expected_rem in (4, 3, 2, 1, 0):
            res = c.post("/api/auth/signup/verify-otp", json={"email": "priya@example.com", "otp": bad})
            self.assertEqual(res.status_code, 401)
            self.assertIn(f"{expected_rem} attempts remaining", res.json()["detail"])
        self.assertEqual(c.post("/api/auth/signup/verify-otp", json={"email": "priya@example.com", "otp": otp}).status_code, 401)

        self._clear_limits()
        self._clear_tokens()
        r1 = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Priya Nair", "email": "priya2@example.com", "password": "Priya!LongPass2026", "country_code": "+91",
            "phone_national": "9811122233", "tos_accepted": True, "marketing_opt_in": False,
        })
        otp1 = r1.json()["dev_otp"]
        past = datetime.now(timezone.utc) - timedelta(seconds=35)
        main.auth_store.db.auth_tokens.update_many({}, {"$set": {"created_at": past}})
        for t in main.auth_store._mem_tokens:
            t["created_at"] = past
        r2 = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Priya Nair", "email": "priya2@example.com", "password": "Priya!LongPass2026", "country_code": "+91",
            "phone_national": "9811122233", "tos_accepted": True, "marketing_opt_in": False,
        })
        otp2 = r2.json()["dev_otp"]
        self.assertEqual(c.post("/api/auth/signup/verify-otp", json={"email": "priya2@example.com", "otp": otp1}).status_code, 401)

        def _try():
            return TestClient(main.app).post("/api/auth/signup/verify-otp", json={"email": "priya2@example.com", "otp": otp2}).status_code

        with ThreadPoolExecutor(max_workers=4) as ex:
            codes = list(ex.map(lambda _: _try(), range(4)))
        self.assertEqual(codes.count(200), 1)

    def test_10_password_first_then_otp_and_breached_check(self):
        self._clear_limits()
        self._clear_tokens()
        c = TestClient(main.app)
        r_bad = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Test User", "email": "pw_user@example.com", "password": "password123",
            "country_code": "+91", "phone_national": "9876501234", "tos_accepted": True, "marketing_opt_in": False,
        })
        self.assertEqual(r_bad.status_code, 422)

        r_ok = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Test User", "email": "pw_user@example.com", "password": "CorrectHorseBattery99",
            "country_code": "+91", "phone_national": "9876501234", "tos_accepted": True, "marketing_opt_in": False,
        })
        self.assertEqual(r_ok.status_code, 200)
        v_ok = c.post("/api/auth/signup/verify-otp", json={"email": "pw_user@example.com", "otp": r_ok.json()["dev_otp"]})
        self.assertEqual(v_ok.status_code, 200)

        l_wrong = c.post("/api/auth/login/password", json={"email": "pw_user@example.com", "password": "WrongPassword99"})
        l_unk = c.post("/api/auth/login/password", json={"email": "nobody_here@example.com", "password": "WrongPassword99"})
        self.assertEqual(l_wrong.status_code, 401)
        self.assertEqual(l_unk.status_code, 401)
        self.assertEqual(l_wrong.json()["detail"], l_unk.json()["detail"])

        self._clear_tokens()
        l_ok = c.post("/api/auth/login/password", json={"email": "pw_user@example.com", "password": "CorrectHorseBattery99"})
        self.assertEqual(l_ok.status_code, 200)
        v2 = c.post("/api/auth/verify-otp", json={"email": "pw_user@example.com", "otp": l_ok.json()["dev_otp"]})
        self.assertEqual(v2.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 200)

    def test_11_dpdp_account_deletion_reauth_cascade_ram_scrub_and_503(self):
        """Verify 10m re-auth 403, fail-closed 503 preserving cookies, PII scrub, 7-collection cascade & RAM scrub."""
        self._clear_limits()
        self._clear_tokens()
        c = TestClient(main.app)
        email = "dpdp_erasure@example.com"
        r = c.post("/api/auth/signup/request-otp", json={
            "full_name": "DPDP Subject",
            "email": email,
            "password": "StrongDpdpPassword99",
            "country_code": "+91",
            "phone_national": "9876543211",
            "tos_accepted": True,
            "marketing_opt_in": True,
        })
        self.assertEqual(r.status_code, 200)
        v = c.post("/api/auth/signup/verify-otp", json={"email": email, "otp": r.json()["dev_otp"]})
        self.assertEqual(v.status_code, 200)
        uid = v.json()["user"]["user_id"]
        csrf = v.cookies.get("resulistic_csrf")
        sess_cookie = v.cookies.get("resulistic_session")
        s_hash = hash_secret(sess_cookie)

        # 1. Stale session (> 10 minutes old) must fail with 403
        stale_time = datetime.now(timezone.utc) - timedelta(minutes=11)
        main.auth_store.db.sessions.update_one({"session_hash": s_hash}, {"$set": {"created_at": stale_time}})
        r_stale = c.delete("/api/auth/account", headers={"X-CSRF-Token": csrf})
        self.assertEqual(r_stale.status_code, 403)

        # Restore fresh session created_at
        main.auth_store.db.sessions.update_one(
            {"session_hash": s_hash}, {"$set": {"created_at": datetime.now(timezone.utc)}}
        )

        # 2. Fail-closed 503 on PyMongoError must abort deletion AND preserve active session cookies
        with patch.object(main.auth_store, "delete_user_and_sessions", side_effect=PyMongoError("atlas down")):
            r_503 = c.delete("/api/auth/account", headers={"X-CSRF-Token": csrf})
        self.assertEqual(r_503.status_code, 503)
        self.assertEqual(c.get("/api/auth/me").status_code, 200)

        # 3. Populate all 7 collections + RAM caches for uid
        main.db.resumes.insert_one({"_id": uid, "raw_text": "secret"})
        main.db.test_sessions.insert_one({"session_id": "s_top", "user_id": uid})
        main.db.test_sessions.insert_one({"session_id": "s_nest", "frontend_payload": {"user_id": uid}})
        main.db.test_submissions.insert_one({"session_id": "s_top", "user_id": uid})
        main.db.submissions.insert_one({"user_id": uid, "code": "x"})
        main.db.user_test_state.insert_one({"_id": {"user_id": uid, "skill": "DSA"}, "hard_pointer": 1})
        main.db.auth_tokens.insert_one({
            "_id": "tok_dpdp_extra",
            "kind": "otp",
            "email_canonical": email,
            "user_id": uid,
            "token_hash": "h",
            "used_at": None,
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
        })
        main._parsed_resumes[uid] = {"_id": uid}
        main._mock_sessions["ms_dpdp"] = {"session_id": "ms_dpdp", "user_id": uid}
        main._mock_submitted_sessions.add(("ms_dpdp", uid))
        main.auth_mailer.dev_preview_otps[email] = "123456"

        # 4. Execute DELETE /api/auth/account -> 200, PII scrubbed, 7 collections & RAM cleared
        r_del = c.delete("/api/auth/account", headers={"X-CSRF-Token": csrf})
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 401)

        scrubbed = main.db.users.find_one({"_id": uid})
        self.assertIsNotNone(scrubbed)
        self.assertTrue(scrubbed["email_canonical"].endswith("@deleted.invalid"))
        self.assertEqual(scrubbed["full_name"], "")
        self.assertEqual(scrubbed["phone_e164"], "")
        self.assertEqual(scrubbed["password_hash"], "")
        self.assertEqual(scrubbed["mfa_methods"], {"passkeys": [], "totp_enabled": False})
        self.assertFalse(scrubbed["marketing_opt_in"])
        self.assertIsNotNone(scrubbed["deleted_at"])

        self.assertEqual(main.db.sessions.count_documents({"user_id": uid}), 0)
        self.assertEqual(main.db.auth_tokens.count_documents({"$or": [{"user_id": uid}, {"email_canonical": email}]}), 0)
        self.assertEqual(main.db.resumes.count_documents({"_id": uid}), 0)
        self.assertEqual(main.db.test_sessions.count_documents({"$or": [{"user_id": uid}, {"frontend_payload.user_id": uid}]}), 0)
        self.assertEqual(main.db.test_submissions.count_documents({"user_id": uid}), 0)
        self.assertEqual(main.db.submissions.count_documents({"user_id": uid}), 0)
        self.assertEqual(main.db.user_test_state.count_documents({"$or": [{"_id.user_id": uid}, {"user_id": uid}]}), 0)

        self.assertNotIn(uid, main._parsed_resumes)
        self.assertNotIn("ms_dpdp", main._mock_sessions)
        self.assertNotIn(("ms_dpdp", uid), main._mock_submitted_sessions)
        self.assertNotIn(email, main.auth_mailer.dev_preview_otps)

    def test_12_auth_ping_and_confirm_email_change_atomic_isolation(self):
        """Verify POST /api/auth/ping heartbeat and atomic user_id filter + full revocation in confirm_email_change."""
        self._clear_limits()
        self._clear_tokens()
        c1 = TestClient(main.app)
        email_a = "ping_alice@example.com"
        r_a = c1.post("/api/auth/request-otp", json={"email": email_a})
        v_a = c1.post("/api/auth/verify-otp", json={"email": email_a, "otp": r_a.json()["dev_otp"]})
        csrf_a1 = v_a.cookies.get("resulistic_csrf")
        s_a1 = v_a.cookies.get("resulistic_session")

        # Second device session for Alice
        self._clear_tokens()
        c2 = TestClient(main.app)
        r_a2 = c2.post("/api/auth/request-otp", json={"email": email_a})
        v_a2 = c2.post("/api/auth/verify-otp", json={"email": email_a, "otp": r_a2.json()["dev_otp"]})
        self.assertEqual(v_a2.status_code, 200)

        # Unauthenticated & missing CSRF ping rejected
        self.assertEqual(TestClient(main.app).post("/api/auth/ping", json={}).status_code, 401)
        self.assertEqual(c1.post("/api/auth/ping", json={}).status_code, 403)

        # Simulate older last_seen_at / shorter idle_expires_at then ping
        s_hash1 = hash_secret(s_a1)
        old_seen = datetime.now(timezone.utc) - timedelta(minutes=20)
        old_idle = datetime.now(timezone.utc) + timedelta(minutes=10)
        main.auth_store.db.sessions.update_one(
            {"session_hash": s_hash1}, {"$set": {"last_seen_at": old_seen, "idle_expires_at": old_idle}}
        )
        ping = c1.post("/api/auth/ping", json={}, headers={"X-CSRF-Token": csrf_a1})
        self.assertEqual(ping.status_code, 200)
        p_body = ping.json()
        self.assertTrue(p_body["ok"])
        for k in ("idle_expires_at", "absolute_expires_at", "server_time"):
            self.assertIn(k, p_body)
        refreshed = main.auth_store.db.sessions.find_one({"session_hash": s_hash1})
        self.assertGreater(refreshed["last_seen_at"], old_seen)
        self.assertGreater(refreshed["idle_expires_at"], old_idle)

        # Request email change for Alice -> capture token
        chg = c1.post(
            "/api/auth/email-change/request",
            json={"new_email": "ping_alice_new@example.com"},
            headers={"X-CSRF-Token": csrf_a1},
        )
        self.assertEqual(chg.status_code, 200)
        tok = main.auth_mailer.dev_preview_otps["ping_alice_new@example.com"]

        # Bob attempts to consume Alice's token -> 400 AND token remains unconsumed for Alice
        c_bob = TestClient(main.app)
        r_bob = c_bob.post("/api/auth/request-otp", json={"email": "ping_bob@example.com"})
        v_bob = c_bob.post("/api/auth/verify-otp", json={"email": "ping_bob@example.com", "otp": r_bob.json()["dev_otp"]})
        csrf_bob = v_bob.cookies.get("resulistic_csrf")
        steal = c_bob.post(
            "/api/auth/email-change/confirm",
            json={"token": tok},
            headers={"X-CSRF-Token": csrf_bob},
        )
        self.assertEqual(steal.status_code, 400)

        # Alice confirms with her own token -> 200 AND c2 (Alice's other device session) is revoked!
        conf = c1.post("/api/auth/email-change/confirm", json={"token": tok}, headers={"X-CSRF-Token": csrf_a1})
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(c1.get("/api/auth/me").status_code, 200)
        self.assertEqual(c2.get("/api/auth/me").status_code, 401)

    def test_13_dev_otp_omitted_when_preview_disabled(self):
        """Verify response_model_exclude_none=True omits dev_otp key when ALLOW_DEV_OTP_PREVIEW=0."""
        self._clear_limits()
        self._clear_tokens()
        with patch.dict(os.environ, {"ALLOW_DEV_OTP_PREVIEW": "0"}):
            r_otp = self.client.post("/api/auth/request-otp", json={"email": "omit1@example.com"})
            self.assertEqual(r_otp.status_code, 200)
            self.assertNotIn("dev_otp", r_otp.json())

            r_su = self.client.post("/api/auth/signup/request-otp", json={
                "full_name": "Omit User",
                "email": "omit2@example.com",
                "password": "StrongOmitPassword99",
                "country_code": "+91",
                "phone_national": "9876543212",
                "tos_accepted": True,
                "marketing_opt_in": False,
            })
            self.assertEqual(r_su.status_code, 200)
            self.assertNotIn("dev_otp", r_su.json())
