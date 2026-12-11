"""Unit and regression tests for Sprint 0 P0 & Sprint 1 P1 fixes."""

import os
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pymongo import ReadPreference

import main
from extraction.section_splitter import splitter
from skill_test.code_evaluator import evaluate_code, mock_evaluate_code
from tests.conftest import authenticate_test_client

ROOT = Path(__file__).resolve().parents[2]


class P0RegressionsTests(unittest.TestCase):
    def test_p0_1_requirements_include_argon2_and_idna(self):
        req_text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("argon2-cffi>=", req_text)
        self.assertIn("idna>=", req_text)
        import argon2  # noqa: F401
        import idna  # noqa: F401

    def test_p0_2_mongo_tz_aware_primary_and_naive_rate_limit_safety(self):
        self.assertTrue(main.client.codec_options.tz_aware)
        self.assertEqual(main.client.read_preference, ReadPreference.PRIMARY)

        main.auth_store._mem_limits.clear()
        naive_future = datetime.utcnow() + timedelta(seconds=60)
        main.auth_store._mem_limits["k_naive"] = {"key": "k_naive", "count": 1, "expires_at": naive_future}
        orig_until = main.auth_store._db_backoff_until
        try:
            main.auth_store._db_backoff_until = float("inf")
            self.assertTrue(main.auth_store.check_and_increment_rate_limit("k_naive", limit=5, window_seconds=60))
        finally:
            main.auth_store._db_backoff_until = orig_until

    def test_p0_4_prod_startup_guards_and_dev_otp_default_off(self):
        with patch.dict(os.environ, {"APP_ENV": "production", "AUTH_EMAIL_PROVIDER": "console"}, clear=False):
            with self.assertRaises(RuntimeError):
                main.validate_runtime_security()

        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "AUTH_EMAIL_PROVIDER": "resend",
                "ALLOW_DEV_OTP_PREVIEW": "1",
            },
            clear=False,
        ):
            with self.assertRaises(RuntimeError):
                main.validate_runtime_security()

        main.auth_store._mem_limits.clear()
        main.auth_store.db.rate_limits.delete_many({})
        with patch.dict(os.environ, {"ALLOW_DEV_OTP_PREVIEW": "0"}):
            c = TestClient(main.app)
            r = c.post("/api/auth/request-otp", json={"email": "no_preview@example.com"})
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("dev_otp", r.json())

    def test_p0_7_and_p0_8_scoring_denominators_and_stub_rejection(self):
        stub_res = mock_evaluate_code("if True: pass")
        self.assertFalse(stub_res["passed"])
        self.assertEqual(stub_res["score"], 0)

        words_20 = " ".join(["word"] * 20)
        syntax_res = mock_evaluate_code(words_20)
        self.assertFalse(syntax_res["passed"])
        self.assertLessEqual(syntax_res["score"], 20)

        c, _uid, csrf = authenticate_test_client("scorer@example.com")
        start = c.post(
            "/api/start-test",
            json={"mode": "mock", "selected_skills": ["Python"]},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(start.status_code, 200)
        sid = start.json()["session_id"]
        corr0 = main._mock_sessions[sid]["evaluation_key"]["0"]["correct_answer"]

        sub = c.post(
            "/api/submit-test",
            json={
                "session_id": sid,
                "answers": [
                    {"q_index": 0, "user_answer": corr0},
                    {"q_index": 20, "user_answer": "if True: pass"},
                    {"q_index": 23, "user_answer": "if True: pass"},
                ],
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(sub.status_code, 200, sub.text)
        body = sub.json()
        self.assertLessEqual(body["score"], 5.0)
        self.assertEqual(body["mcq_marks"], 1.0)
        self.assertEqual(body["moderate_marks"], 0.0)
        self.assertEqual(body["hard_marks"], 0.0)

    def test_p0_8_injected_client_fallback_and_xml_delimiters(self):
        captured_prompts = []

        class _CapturingClient:
            def __init__(self):
                self.chat = self
                self.completions = self

            def create(self, **kwargs):
                captured_prompts.append(kwargs["messages"][1]["content"])
                raise RuntimeError("primary failure")

        with self.assertRaises(RuntimeError):
            evaluate_code(
                "def f():\n    return 1",
                "desc",
                "sol",
                client=_CapturingClient(),
                mock=False,
                max_retries=1,
            )
        self.assertIn("<candidate_code>", captured_prompts[0])
        self.assertIn("</candidate_code>", captured_prompts[0])

        models_seen = []

        class _FailingGroq:
            def __init__(self, api_key=None):
                self.chat = self
                self.completions = self

            def create(self, **kwargs):
                models_seen.append(kwargs["model"])
                raise RuntimeError("model unavailable")

        with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_test_key", "GROQ_MOCK": "0"}):
            with patch("skill_test.code_evaluator.Groq", _FailingGroq):
                res = evaluate_code("if True: pass", "desc", "sol", client=None, mock=False, max_retries=1)
        self.assertGreater(len(models_seen), 1)
        self.assertFalse(res["passed"])
        self.assertEqual(res["score"], 0)

    def test_p0_9_section_splitter_preserves_lowercase_summary(self):
        summary = "Passionate Software Engineer building scalable AI systems."
        out = splitter(summary)
        self.assertEqual(out["SUMMARY"], summary)

    def test_p0_10_to_p0_12_frontend_regression_guards(self):
        auth_js = (ROOT / "static" / "auth.js").read_text(encoding="utf-8")
        index_html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")

        self.assertIn("S.authErr = msg;\n          S.authBusy = false;\n          renderLoginGateway();", auth_js)
        self.assertIn("S.authErr = e.detail || e.message || 'Invalid OTP.'; S.authBusy = false; renderLoginGateway();", auth_js)
        self.assertIn("stopTimer?.();", auth_js)
        self.assertIn("resetSessionState?.();", auth_js)
        self.assertIn("Could not delete account.", auth_js)
        self.assertNotIn("purgeAssessment(sid);\n try { S.quizResults", index_html)
        self.assertIn("auto_submitted: Boolean(auto_submitted)", index_html)
        self.assertIn("p.userId !== authedUid", index_html)
        self.assertLess(index_html.index("api.authMe()"), index_html.index("restoreActiveSession();"))
        self.assertNotIn("user-id-input", index_html)
        self.assertIn("t.id === 'code-editor' && k === 'Escape'", index_html)
        self.assertIn('aria-label="Custom skill name"', index_html)
        self.assertIn("Code editor", index_html)

    def test_s1_health_and_auth_me_include_server_time_and_profile(self):
        c, _uid, _csrf = authenticate_test_client("s1_meta@example.com")
        h = c.get("/api/health")
        self.assertEqual(h.status_code, 200)
        self.assertIn("server_time", h.json())
        datetime.fromisoformat(h.json()["server_time"])

        me = c.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        body = me.json()
        self.assertIn("server_time", body)
        self.assertIn("full_name", body["user"])
        self.assertIn("phone_e164", body["user"])

    def test_s1_predict_salary_case_a_reachability_and_experience_tier(self):
        """Case A runs when no scores/skills passed even if resume exists, forwarding experience_tier."""
        c, uid, csrf = authenticate_test_client("s1_case_a@example.com")
        main.db.resumes.insert_one({
            "_id": uid,
            "sections": {"education": "B.Tech from NIT Trichy"},
            "raw_text": "Graduated from NIT Trichy",
            "enrichment": {
                "skills": {"high": ["Python", "FastAPI"], "medium": ["Docker"]},
                "predicted_job_domain": "Backend Web Development",
            },
        })
        main.db.test_submissions.insert_one({
            "user_id": uid,
            "score": 85.0,
            "submitted_at": "2026-12-05T10:00:00+00:00",
        })

        r_fresher = c.post(
            "/api/predict-salary",
            json={"experience_tier": "fresher"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(r_fresher.status_code, 200, r_fresher.text)
        r_mid = c.post(
            "/api/predict-salary",
            json={"experience_tier": "mid_level"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(r_mid.status_code, 200, r_mid.text)
        self.assertGreater(r_mid.json()["predicted_lpa"], r_fresher.json()["predicted_lpa"])
        # Case A persists predicted_salary_lpa back into db.resumes
        updated_resume = main.db.resumes.find_one({"_id": uid})
        self.assertEqual(updated_resume["enrichment"]["predicted_salary_lpa"], r_mid.json()["predicted_lpa"])

    def test_s1_extra_forbid_422_on_strict_routes(self):
        c, _uid, csrf = authenticate_test_client("s1_forbid@example.com")
        for path, payload in (
            ("/api/start-test", {"mode": "mock", "unexpected_field": 1}),
            ("/api/submit-test", {"session_id": "s", "answers": [], "unexpected_field": 1}),
            ("/api/predict-domain", {"skills": ["Python"], "unexpected_field": 1}),
            ("/api/predict-salary", {"skills": ["Python"], "unexpected_field": 1}),
        ):
            r = c.post(path, json=payload, headers={"X-CSRF-Token": csrf})
            self.assertEqual(r.status_code, 422, f"{path} did not reject unknown field: {r.text}")
