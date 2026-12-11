"""Empirical Adversarial Stress Suite for ResuListic Milestone 7 (120m aligned, real OTP auth)."""

import io
import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone

import main
from tests.conftest import authenticate_test_client


class ChallengerM7EmpiricalTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api_client, cls.uid, cls.csrf = authenticate_test_client("challenger_m7@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}

    def test_c1_unsupported_extensions(self):
        adversarial_filenames = [
            ("resume.txt", "text/plain"),
            ("malicious_payload.exe", "application/x-msdownload"),
            ("firmware.bin", "application/octet-stream"),
            ("exploit.py", "text/x-python"),
            ("installer.sh", "application/x-sh"),
            ("payload.bat", "application/x-bat"),
            ("bundle.zip", "application/zip"),
            ("archive.tar.gz", "application/gzip"),
            ("resume_without_extension", "application/octet-stream"),
            ("resume.pdf.exe", "application/x-msdownload"),
            ("UPPERCASE.TXT", "text/plain"),
        ]
        for fname, mime in adversarial_filenames:
            with self.subTest(filename=fname):
                resp = self.api_client.post(
                    "/api/parse-resume",
                    data={"user_id": self.uid},
                    files={"file": (fname, io.BytesIO(b"dummy payload"), mime)},
                    headers=self.headers,
                )
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.json().get("detail"), "Unsupported file format.")

    def test_c1_05_empty_filename_rejected(self):
        resp = self.api_client.post(
            "/api/parse-resume",
            data={"user_id": self.uid},
            files={"file": ("", io.BytesIO(os.urandom(16)), "application/octet-stream")},
            headers=self.headers,
        )
        self.assertIn(resp.status_code, [400, 422])

    def _create_mock_session(self, session_id: str, minutes_elapsed: float, time_limit: int = 120):
        now_dt = datetime.now(timezone.utc)
        started_dt = now_dt - timedelta(minutes=minutes_elapsed)
        expires_dt = started_dt + timedelta(minutes=time_limit)

        doc = {
            "session_id": session_id,
            "user_id": self.uid,
            "started_at": started_dt.isoformat(),
            "expires_at": expires_dt.isoformat(),
            "time_limit_minutes": time_limit,
            "frontend_payload": {
                "session_id": session_id,
                "user_id": self.uid,
                "started_at": started_dt.isoformat(),
                "expires_at": expires_dt.isoformat(),
                "time_limit_minutes": time_limit,
                "questions": [
                    {"q_index": 0, "question_type": "mcq", "question": "What is Python?"},
                    {"q_index": 1, "question_type": "mcq", "question": "What is Big O?"},
                ],
            },
            "evaluation_key": {
                "0": {"question_type": "mcq", "correct_answer": "A"},
                "1": {"question_type": "mcq", "correct_answer": "B"},
            },
        }
        main.db.test_sessions.insert_one(doc)
        return doc

    def test_c2_01_expired_session_submission_at_121_minutes(self):
        sid = f"challenger_exp_121m_{uuid.uuid4().hex[:6]}"
        self._create_mock_session(sid, minutes_elapsed=121.0, time_limit=120)

        resp = self.api_client.post(
            "/api/submit-test",
            json={"session_id": sid, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "A"}, {"q_index": 1, "user_answer": "C"}]},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "submitted_expired")
        self.assertTrue(body["is_expired"])
        self.assertGreaterEqual(body["duration_seconds"], 7200.0)
        self.assertEqual(body["mcq_score"], 5.0)

    def test_c2_02_active_session_within_120m_deadline(self):
        sid = f"challenger_active_95m_{uuid.uuid4().hex[:6]}"
        self._create_mock_session(sid, minutes_elapsed=95.0, time_limit=120)

        resp = self.api_client.post(
            "/api/submit-test",
            json={"session_id": sid, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "A"}, {"q_index": 1, "user_answer": "B"}]},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "submitted")
        self.assertFalse(body["is_expired"])
        self.assertEqual(body["mcq_score"], 10.0)

    def test_c2_03_duplicate_expired_submission_returns_409(self):
        sid = f"challenger_re_submit_{uuid.uuid4().hex[:6]}"
        self._create_mock_session(sid, minutes_elapsed=125.0, time_limit=120)

        payload = {"session_id": sid, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "A"}]}
        resp1 = self.api_client.post("/api/submit-test", json=payload, headers=self.headers)
        self.assertEqual(resp1.status_code, 200)
        resp2 = self.api_client.post("/api/submit-test", json=payload, headers=self.headers)
        self.assertEqual(resp2.status_code, 409)

    def test_c3_syntax_and_empty_code_evaluation(self):
        broken_snippets = [
            "def broken(:\n    pass",
            "for i in range(10)\n    print(i)",
            "def foo():\nx = 1\nreturn x",
            "@@@ ### $$$ %%%",
            "",
            "   \n\t  ",
        ]
        for code in broken_snippets:
            resp = self.api_client.post(
                "/api/evaluate",
                json={"user_id": self.uid, "question_id": "demo_mod_1", "code": code, "mock": True},
                headers=self.headers,
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertFalse(data["passed"])
            self.assertLessEqual(data["score"], 30)

    def test_c4_extreme_boundary_scores_clamping(self):
        for case in (
            {"mcq_score": -999.0, "coding_score": -500.0, "skills": ["Python", "SQL"]},
            {"mcq_score": 9999.0, "coding_score": 5000.0, "skills": ["React", "CSS"]},
            {"mcq_score": 4.5, "coding_score": 85.0, "skills": ["Python"]},
        ):
            resp = self.api_client.post("/api/predict-domain", json=case, headers=self.headers)
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertGreaterEqual(data["confidence"], 0.0)
            self.assertLessEqual(data["confidence"], 1.0)

        sal_low = self.api_client.post(
            "/api/predict-salary",
            json={"skills": [], "domain": "Backend Web Development", "mcq_score": -1000.0, "coding_score": -500.0, "experience_tier": "fresher"},
            headers=self.headers,
        )
        self.assertEqual(sal_low.status_code, 200)
        self.assertTrue(sal_low.json()["is_unemployed"])
        self.assertEqual(sal_low.json()["predicted_lpa"], 0.0)

        sal_high = self.api_client.post(
            "/api/predict-salary",
            json={"skills": ["Kubernetes", "AWS", "PyTorch", "System Design"], "domain": "Cloud & DevOps", "mcq_score": 99999.0, "coding_score": 88888.0, "experience_tier": "mid_level"},
            headers=self.headers,
        )
        self.assertEqual(sal_high.status_code, 200)
        self.assertLessEqual(sal_high.json()["predicted_lpa"], 30.0)

    def test_c5_nonexistent_and_idor_queries(self):
        # Cross-user IDOR returns 403
        self.assertEqual(self.api_client.get(f"/api/user-skills/ghost_{uuid.uuid4().hex}").status_code, 403)
        # Authenticated user with no resume returns 404
        self.assertEqual(self.api_client.get(f"/api/user-skills/{self.uid}").status_code, 404)
        self.assertEqual(
            self.api_client.post("/api/start-test", json={"user_id": self.uid, "selected_skills": ["Python"]}, headers=self.headers).status_code,
            404,
        )
        self.assertEqual(
            self.api_client.post("/api/submit-test", json={"session_id": f"ghost_{uuid.uuid4().hex}", "user_id": self.uid, "answers": []}, headers=self.headers).status_code,
            404,
        )
        self.assertEqual(
            self.api_client.post("/api/predict-domain", json={"user_id": self.uid}, headers=self.headers).status_code,
            404,
        )
        self.assertEqual(
            self.api_client.post("/api/predict-salary", json={"user_id": self.uid}, headers=self.headers).status_code,
            404,
        )
        self.assertEqual(
            self.api_client.post("/api/evaluate", json={"user_id": self.uid, "question_id": f"ghost_q_{uuid.uuid4().hex}", "code": "def solve(): return 42", "mock": True}, headers=self.headers).status_code,
            404,
        )
