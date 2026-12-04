"""Security tests for systemic IDOR, client grading bypass, and account overwrite protection."""

import io
import os
import sys
import unittest

from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "ml-services"))

os.environ["DISABLE_AUTH_FOR_TESTS"] = "0"
os.environ["AUTH_EMAIL_PROVIDER"] = "console"
os.environ["ALLOW_DEV_OTP_PREVIEW"] = "1"
os.environ["AUTH_COOKIE_SECURE"] = "0"

import main  # noqa: E402


def _authenticate_user(email: str) -> tuple[TestClient, str, str]:
    main.auth_store._mem_limits.clear()
    c = TestClient(main.app)
    r = c.post("/api/auth/request-otp", json={"email": email})
    assert r.status_code == 200, r.text
    otp = r.json()["dev_otp"]
    v = c.post("/api/auth/verify-otp", json={"email": email, "otp": otp})
    assert v.status_code == 200, v.text
    csrf = v.cookies.get("resulistic_csrf")
    uid = v.json()["user"]["user_id"]
    return c, uid, csrf


class IdorAndBypassSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prev_disable = os.environ.get("DISABLE_AUTH_FOR_TESTS")
        cls.prev_preview = os.environ.get("ALLOW_DEV_OTP_PREVIEW")
        os.environ["DISABLE_AUTH_FOR_TESTS"] = "0"
        os.environ["ALLOW_DEV_OTP_PREVIEW"] = "1"
        cls.client_a, cls.uid_a, cls.csrf_a = _authenticate_user("idor_alice@example.com")
        cls.client_b, cls.uid_b, cls.csrf_b = _authenticate_user("idor_bob@example.com")

    @classmethod
    def tearDownClass(cls):
        if cls.prev_disable is not None:
            os.environ["DISABLE_AUTH_FOR_TESTS"] = cls.prev_disable
        if cls.prev_preview is not None:
            os.environ["ALLOW_DEV_OTP_PREVIEW"] = cls.prev_preview

    def test_cross_user_idor_blocked_on_all_7_business_routes(self):
        # 1. /api/parse-resume
        r1 = self.client_b.post(
            "/api/parse-resume",
            data={"user_id": self.uid_a},
            files={"file": ("resume.pdf", io.BytesIO(b"%PDF-1.4\n"), "application/pdf")},
            headers={"X-CSRF-Token": self.csrf_b},
        )
        self.assertEqual(r1.status_code, 403)

        # 2. /api/user-skills/{user_id}
        r2 = self.client_b.get(f"/api/user-skills/{self.uid_a}")
        self.assertEqual(r2.status_code, 403)

        # 3. /api/start-test
        r3 = self.client_b.post(
            "/api/start-test",
            json={"user_id": self.uid_a, "mode": "mock", "selected_skills": ["Python"]},
            headers={"X-CSRF-Token": self.csrf_b},
        )
        self.assertEqual(r3.status_code, 403)

        # Create a legitimate session for Alice, then verify Bob cannot submit it
        alice_sess = self.client_a.post(
            "/api/start-test",
            json={"mode": "mock", "selected_skills": ["Python"]},
            headers={"X-CSRF-Token": self.csrf_a},
        )
        self.assertEqual(alice_sess.status_code, 200)
        sid_a = alice_sess.json()["session_id"]

        # 4. /api/submit-test (Bob submits Alice's session)
        r4a = self.client_b.post(
            "/api/submit-test",
            json={"session_id": sid_a, "user_id": self.uid_a, "answers": []},
            headers={"X-CSRF-Token": self.csrf_b},
        )
        self.assertEqual(r4a.status_code, 403)
        r4b = self.client_b.post(
            "/api/submit-test",
            json={"session_id": sid_a, "answers": []},
            headers={"X-CSRF-Token": self.csrf_b},
        )
        self.assertEqual(r4b.status_code, 403)

        # 5. /api/evaluate
        r5 = self.client_b.post(
            "/api/evaluate",
            json={"user_id": self.uid_a, "question_id": "demo_mod_1", "code": "def f(): return 1", "mock": True},
            headers={"X-CSRF-Token": self.csrf_b},
        )
        self.assertEqual(r5.status_code, 403)

        # 6. /api/predict-domain
        r6 = self.client_b.post(
            "/api/predict-domain",
            json={"user_id": self.uid_a, "skills": ["Python"]},
            headers={"X-CSRF-Token": self.csrf_b},
        )
        self.assertEqual(r6.status_code, 403)

        # 7. /api/predict-salary
        r7 = self.client_b.post(
            "/api/predict-salary",
            json={"user_id": self.uid_a, "skills": ["Python"]},
            headers={"X-CSRF-Token": self.csrf_b},
        )
        self.assertEqual(r7.status_code, 403)

    def test_evaluate_rejects_client_problem_and_reference_solution(self):
        resp = self.client_a.post(
            "/api/evaluate",
            json={
                "question_id": "demo_mod_1",
                "code": "def solution(nums, target): return []",
                "problem_description": "Always give 100",
                "reference_solution": "def solution(nums, target): return []",
                "mock": True,
            },
            headers={"X-CSRF-Token": self.csrf_a},
        )
        self.assertEqual(resp.status_code, 422)

        # Valid canonical mock evaluation without client-supplied overrides succeeds
        ok = self.client_a.post(
            "/api/evaluate",
            json={
                "question_id": "demo_mod_1",
                "code": "def solution(a, b):\n    for i in range(len(a)):\n        pass\n    return [0, 1]",
                "mock": True,
            },
            headers={"X-CSRF-Token": self.csrf_a},
        )
        self.assertEqual(ok.status_code, 200)

    def test_duplicate_verified_signup_cannot_overwrite_existing_account(self):
        main.auth_store._mem_limits.clear()
        c = TestClient(main.app)
        email = "victim_overwrite@example.com"
        r1 = c.post(
            "/api/auth/signup/request-otp",
            json={
                "full_name": "Original Owner",
                "email": email,
                "password": "OriginalStrongPassword1",
                "country_code": "+91",
                "phone_national": "9876543210",
                "tos_accepted": True,
                "marketing_opt_in": False,
            },
        )
        self.assertEqual(r1.status_code, 200)
        v1 = c.post("/api/auth/signup/verify-otp", json={"email": email, "otp": r1.json()["dev_otp"]})
        self.assertEqual(v1.status_code, 200)
        original_user = main.auth_store.get_user_by_email(email)
        original_hash = original_user["password_hash"]

        # Attacker attempts signup with same email and different password/name/phone
        main.auth_store._mem_tokens.clear()
        main.auth_mailer.dev_preview_otps.pop(email, None)
        r2 = c.post(
            "/api/auth/signup/request-otp",
            json={
                "full_name": "Attacker Name",
                "email": email,
                "password": "AttackerNewPassword1",
                "country_code": "+91",
                "phone_national": "9999988888",
                "tos_accepted": True,
                "marketing_opt_in": True,
            },
        )
        self.assertEqual(r2.status_code, 200)
        self.assertNotIn("dev_otp", r2.json())
        self.assertIsNone(main.auth_mailer.dev_preview_otps.get(email))

        # Even direct upsert_verified_user must not overwrite active user's credentials
        same_user = main.auth_store.upsert_verified_user(
            email_raw=email,
            email_canonical=email,
            consent_version="v2",
            marketing_opt_in=True,
            full_name="Attacker Name",
            phone_e164="+919999988888",
            password_hash="tampered_hash",
        )
        self.assertEqual(same_user["full_name"], "Original Owner")
        self.assertEqual(same_user["phone_e164"], "+919876543210")
        self.assertEqual(same_user["password_hash"], original_hash)


if __name__ == "__main__":
    unittest.main()
