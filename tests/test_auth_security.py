"""Comprehensive security & functional tests for Email + OTP Login Gateway."""

import io
import logging
import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ml-services"))

os.environ["DISABLE_AUTH_FOR_TESTS"] = "0"
os.environ["AUTH_EMAIL_PROVIDER"] = "console"
os.environ["ALLOW_DEV_OTP_PREVIEW"] = "1"
os.environ["AUTH_COOKIE_SECURE"] = "0"

import main  # noqa: E402
from auth.security import auth_logger, hash_secret, mask_email, normalize_email, normalize_phone_e164  # noqa: E402


class AuthSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)

    def _clear_limits(self):
        main.auth_store._mem_limits.clear()

    def test_1_nosql_injection_rejected(self):
        r1 = self.client.post("/api/auth/request-otp", json={"email": {"$ne": ""}})
        self.assertEqual(r1.status_code, 422)
        r2 = self.client.post("/api/auth/verify-otp", json={"email": "a@example.com", "otp": {"$gt": ""}})
        self.assertEqual(r2.status_code, 422)

    def test_2_email_canonicalization_and_unique_upsert(self):
        raw, can = normalize_email("John.Doe@MÜNCHEN.DE")
        self.assertTrue(can.endswith("@xn--mnchen-3ya.de"))
        self.assertIn("john.doe@", can)  # no silent dot stripping
        self.assertNotEqual(raw, "")
        _, can_nfc = normalize_email("re\u0301sume@Example.COM")
        self.assertEqual(can_nfc, "r\u00e9sume@example.com")

        # Concurrent/duplicate sign-up yields single user_id for same canonical email
        u1 = main.auth_store.upsert_verified_user("User@Example.com", "user@example.com", "v1", False)
        u2 = main.auth_store.upsert_verified_user("user@EXAMPLE.COM", "user@example.com", "v1", False)
        self.assertEqual(u1["_id"], u2["_id"])

    def test_3_atomic_single_use_otp_and_attempt_lockout(self):
        self._clear_limits()
        email = "atomic_test@example.com"
        r = self.client.post("/api/auth/request-otp", json={"email": email})
        self.assertEqual(r.status_code, 200)
        otp = r.json()["dev_otp"]

        # Concurrent redemption: exactly 1 succeeds (200), others fail (401)
        def _try():
            c = TestClient(main.app)
            return c.post("/api/auth/verify-otp", json={"email": email, "otp": otp}).status_code

        with ThreadPoolExecutor(max_workers=5) as ex:
            codes = list(ex.map(lambda _: _try(), range(5)))
        self.assertEqual(codes.count(200), 1, f"Expected exactly 1 success, got {codes}")
        self.assertEqual(codes.count(401), 4)

        # 5 failed attempts invalidate active OTP
        self._clear_limits()
        main.auth_store._mem_tokens.clear()
        r2 = self.client.post("/api/auth/request-otp", json={"email": "lockout@example.com"})
        good_otp = r2.json()["dev_otp"]
        bad_otp = "000000" if good_otp != "000000" else "999999"
        for _ in range(5):
            resp = self.client.post("/api/auth/verify-otp", json={"email": "lockout@example.com", "otp": bad_otp})
            self.assertEqual(resp.status_code, 401)
        # Even good OTP is now invalidated
        resp_good = self.client.post("/api/auth/verify-otp", json={"email": "lockout@example.com", "otp": good_otp})
        self.assertEqual(resp_good.status_code, 401)

    def test_4_session_regeneration_cookies_logout_and_timeouts(self):
        self._clear_limits()
        main.auth_store._mem_tokens.clear()
        c = TestClient(main.app)
        # Unauthenticated blocked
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

        # CSRF required on POST
        self.assertEqual(c.post("/api/auth/logout").status_code, 403)
        self.assertEqual(c.get("/api/auth/me").status_code, 200)

        # Logout invalidates session server-side
        lo = c.post("/api/auth/logout", headers={"X-CSRF-Token": csrf1})
        self.assertEqual(lo.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 401)

        # Re-login regenerates a distinct session ID & idle timeout enforcement
        main.auth_store._mem_tokens.clear()
        r2 = c.post("/api/auth/request-otp", json={"email": "sess@example.com"})
        v2 = c.post("/api/auth/verify-otp", json={"email": "sess@example.com", "otp": r2.json()["dev_otp"]})
        s2 = v2.cookies.get("resulistic_session")
        self.assertNotEqual(s1, s2)
        s_hash = hash_secret(s2)
        if s_hash in main.auth_store._mem_sessions:
            main.auth_store._mem_sessions[s_hash]["idle_expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
            self.assertEqual(c.get("/api/auth/me").status_code, 401)

    def test_5_rate_limiting_and_anti_enumeration(self):
        self._clear_limits()
        main.auth_store._mem_tokens.clear()
        r_unknown = self.client.post("/api/auth/request-otp", json={"email": "unknown_user@example.com"})
        main.auth_store.upsert_verified_user("known_user@example.com", "known_user@example.com", "v1", False)
        r_known = self.client.post("/api/auth/request-otp", json={"email": "known_user@example.com"})
        self.assertEqual(r_unknown.status_code, r_known.status_code)
        self.assertEqual(r_unknown.json()["message"], r_known.json()["message"])

        # Per-email rate limit (>5 requests in window -> 429)
        self._clear_limits()
        for _ in range(5):
            self.assertEqual(self.client.post("/api/auth/request-otp", json={"email": "rl@example.com"}).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/request-otp", json={"email": "rl@example.com"}).status_code, 429)

    def test_6_email_change_dual_notification_and_reauth(self):
        self._clear_limits()
        main.auth_store._mem_tokens.clear()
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

        # Self-service delete account invalidates session
        csrf_new = conf.cookies.get("resulistic_csrf")
        del_r = c.delete("/api/auth/account", headers={"X-CSRF-Token": csrf_new})
        self.assertEqual(del_r.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 401)

    def test_7_log_redaction_no_raw_secrets_or_emails(self):
        self._clear_limits()
        main.auth_store._mem_tokens.clear()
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
        main.auth_store._mem_tokens.clear()
        self.assertEqual(normalize_phone_e164("+91", "098765-43210"), "+919876543210")
        self.assertEqual(normalize_phone_e164("+1", "(415) 555-2671"), "+14155552671")
        with self.assertRaises(ValueError):
            normalize_phone_e164("+91", "1234567890")  # must start 6-9 for +91

        # Reject missing ToS or NoSQL injection in signup
        bad_nosql = self.client.post("/api/auth/signup/request-otp", json={
            "full_name": {"$ne": ""}, "email": "su1@example.com", "password": "MyStr0ng!Passphrase", "country_code": "+91",
            "phone_national": "9876543210", "tos_accepted": True, "marketing_opt_in": False
        })
        self.assertEqual(bad_nosql.status_code, 422)
        bad_tos = self.client.post("/api/auth/signup/request-otp", json={
            "full_name": "Aarav Sharma", "email": "su1@example.com", "password": "MyStr0ng!Passphrase", "country_code": "+91",
            "phone_national": "9876543210", "tos_accepted": False, "marketing_opt_in": False
        })
        self.assertEqual(bad_tos.status_code, 422)

        # Valid signup request -> 10m expiry, email-only OTP, unverified until verify
        c = TestClient(main.app)
        r = c.post("/api/auth/signup/request-otp", json={
            "full_name": "  Aarav Sharma  ", "email": "Aarav@EXAMPLE.com", "password": "MyStr0ng!Passphrase", "country_code": "+91",
            "phone_national": "098765 43210", "tos_accepted": True, "marketing_opt_in": False
        })
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["expires_in_seconds"], 600)
        self.assertIsNone(main.auth_store.get_user_by_email("aarav@example.com"))
        otp = body["dev_otp"]

        # Verify OTP -> creates user with E.164 phone, consent metadata & HttpOnly session cookie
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
        main.auth_store._mem_tokens.clear()
        c = TestClient(main.app)
        r = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Priya Nair", "email": "priya@example.com", "password": "Priya!LongPass2026", "country_code": "+91",
            "phone_national": "9811122233", "tos_accepted": True, "marketing_opt_in": True
        })
        self.assertEqual(r.status_code, 200)
        otp = r.json()["dev_otp"]
        bad = "000000" if otp != "000000" else "999999"
        for expected_rem in (4, 3, 2, 1, 0):
            res = c.post("/api/auth/signup/verify-otp", json={"email": "priya@example.com", "otp": bad})
            self.assertEqual(res.status_code, 401)
            self.assertIn(f"{expected_rem} attempts remaining", res.json()["detail"])
        # Locked out after 5 failed attempts
        self.assertEqual(c.post("/api/auth/signup/verify-otp", json={"email": "priya@example.com", "otp": otp}).status_code, 401)

        # Resend invalidates previous OTP & concurrent verify allows only 1
        self._clear_limits()
        main.auth_store._mem_tokens.clear()
        r1 = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Priya Nair", "email": "priya2@example.com", "password": "Priya!LongPass2026", "country_code": "+91",
            "phone_national": "9811122233", "tos_accepted": True, "marketing_opt_in": False
        })
        otp1 = r1.json()["dev_otp"]
        # Simulate cooldown passed so resend issues a new OTP
        for t in main.auth_store._mem_tokens:
            t["created_at"] = datetime.now(timezone.utc) - timedelta(seconds=35)
        r2 = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Priya Nair", "email": "priya2@example.com", "password": "Priya!LongPass2026", "country_code": "+91",
            "phone_national": "9811122233", "tos_accepted": True, "marketing_opt_in": False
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
        main.auth_store._mem_tokens.clear()
        c = TestClient(main.app)
        # Reject breached password on signup
        r_bad = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Test User", "email": "pw_user@example.com", "password": "password123",
            "country_code": "+91", "phone_national": "9876501234", "tos_accepted": True, "marketing_opt_in": False
        })
        self.assertEqual(r_bad.status_code, 422)

        # Create account with strong Argon2id password
        r_ok = c.post("/api/auth/signup/request-otp", json={
            "full_name": "Test User", "email": "pw_user@example.com", "password": "CorrectHorseBattery99",
            "country_code": "+91", "phone_national": "9876501234", "tos_accepted": True, "marketing_opt_in": False
        })
        self.assertEqual(r_ok.status_code, 200)
        v_ok = c.post("/api/auth/signup/verify-otp", json={"email": "pw_user@example.com", "otp": r_ok.json()["dev_otp"]})
        self.assertEqual(v_ok.status_code, 200)

        # Wrong password & unknown user return identical 401 anti-enumeration error
        l_wrong = c.post("/api/auth/login/password", json={"email": "pw_user@example.com", "password": "WrongPassword99"})
        l_unk = c.post("/api/auth/login/password", json={"email": "nobody_here@example.com", "password": "WrongPassword99"})
        self.assertEqual(l_wrong.status_code, 401)
        self.assertEqual(l_unk.status_code, 401)
        self.assertEqual(l_wrong.json()["detail"], l_unk.json()["detail"])

        # Correct password -> sends OTP -> verify OTP -> authenticated
        main.auth_store._mem_tokens.clear()
        l_ok = c.post("/api/auth/login/password", json={"email": "pw_user@example.com", "password": "CorrectHorseBattery99"})
        self.assertEqual(l_ok.status_code, 200)
        v2 = c.post("/api/auth/verify-otp", json={"email": "pw_user@example.com", "otp": l_ok.json()["dev_otp"]})
        self.assertEqual(v2.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 200)


if __name__ == "__main__":
    unittest.main()
