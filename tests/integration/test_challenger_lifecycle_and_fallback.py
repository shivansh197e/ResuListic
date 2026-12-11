"""Empirical Challenger Test Suite: Candidate Lifecycle Progression & Fallback Resilience."""

import io
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import main
from tests.conftest import authenticate_test_client

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _mock_generated_mcqs(selected_skills, count=20):
    skills = selected_skills if selected_skills else ["Python", "DSA"]
    mcqs = []
    for i in range(count):
        skill = skills[i % len(skills)]
        mcqs.append({
            "public_data": {
                "q_index": i,
                "skill": skill,
                "difficulty": "easy",
                "source": "ai_generated",
                "question_type": "mcq",
                "question": f"What is a primary concept of {skill}?",
                "options": ["A) Encapsulation", "B) Linear scan", "C) Memory allocation", "D) Event loop"],
                "model_used": "mock_test_generator",
            },
            "evaluation_data": {
                "correct_answer": "A",
                "explanation": f"Concept A is foundational for {skill}.",
            },
        })
    return mcqs


class ChallengerLifecycleAndFallbackEmpiricalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client, cls.uid, cls.csrf = authenticate_test_client("lifecycle_emp@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}

    @patch("skill_test.question_selector.generate_mcq_questions", side_effect=_mock_generated_mcqs)
    def test_full_candidate_lifecycle_progression(self, _mock_mcqs):
        test_pdf = PROJECT_ROOT / "ml-services" / "data" / "test_resumes" / "Resume_Shivansh.pdf"
        if not test_pdf.exists():
            test_pdf = PROJECT_ROOT / "Complete_System_Architecture.pdf"

        with open(test_pdf, "rb") as f:
            upload_resp = self.client.post(
                "/api/parse-resume",
                data={"user_id": self.uid},
                files={"file": ("Resume_Shivansh.pdf", f, "application/pdf")},
                headers=self.headers,
            )
        self.assertEqual(upload_resp.status_code, 200, upload_resp.text)
        upload_data = upload_resp.json().get("data", {})
        self.assertEqual(upload_data["_id"], self.uid)
        self.assertGreater(len(upload_data["enrichment"]["skills"]["high"]), 0)

        skills_resp = self.client.get(f"/api/user-skills/{self.uid}")
        self.assertEqual(skills_resp.status_code, 200)
        selected_skills = skills_resp.json()["high_confidence"][:3] or ["Python", "DSA"]

        start_resp = self.client.post(
            "/api/start-test",
            json={"user_id": self.uid, "selected_skills": selected_skills, "mode": "mock"},
            headers=self.headers,
        )
        self.assertEqual(start_resp.status_code, 200, start_resp.text)
        session_data = start_resp.json()
        session_id = session_data["session_id"]

        self.assertEqual(session_data["total_questions"], 25)
        self.assertEqual(len(session_data["questions"]), 25)
        self.assertEqual(session_data["time_limit_minutes"], 120)

        for q in session_data["questions"]:
            self.assertNotIn("correct_answer", q)
            self.assertNotIn("explanation", q)

        eval_resp = self.client.post(
            "/api/evaluate",
            json={
                "user_id": self.uid,
                "question_id": "demo_mod_1",
                "code": "def solution(*args):\n    return True\n",
                "mock": True,
            },
            headers=self.headers,
        )
        self.assertEqual(eval_resp.status_code, 200, eval_resp.text)
        for k in ("score", "passed", "time_complexity", "feedback"):
            self.assertIn(k, eval_resp.json())

        answers = [{"q_index": i, "user_answer": "A"} for i in range(20)]
        submit_resp = self.client.post(
            "/api/submit-test",
            json={"session_id": session_id, "user_id": self.uid, "answers": answers},
            headers=self.headers,
        )
        self.assertEqual(submit_resp.status_code, 200, submit_resp.text)
        submit_data = submit_resp.json()
        self.assertEqual(submit_data["status"], "submitted")
        self.assertFalse(submit_data["is_expired"])

        domain_resp = self.client.post(
            "/api/predict-domain",
            json={"user_id": self.uid, "skills": selected_skills, "mcq_score": 85.0, "coding_score": 90.0},
            headers=self.headers,
        )
        self.assertEqual(domain_resp.status_code, 200)
        primary_domain = domain_resp.json()["primary_domain"]

        salary_resp = self.client.post(
            "/api/predict-salary",
            json={"user_id": self.uid, "skills": selected_skills, "domain": primary_domain, "mcq_score": 85.0, "coding_score": 90.0, "experience_tier": "mid_level"},
            headers=self.headers,
        )
        self.assertEqual(salary_resp.status_code, 200)
        self.assertGreaterEqual(salary_resp.json()["predicted_lpa"], 0.0)
        self.assertLessEqual(salary_resp.json()["predicted_lpa"], 30.0)

    def test_fallback_unsupported_upload_format(self):
        resp = self.client.post(
            "/api/parse-resume",
            data={"user_id": self.uid},
            files={"file": ("script.sh", io.BytesIO(b"#!/bin/bash\necho hello"), "application/x-sh")},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 400)

    def test_fallback_malformed_evaluate_json(self):
        resp = self.client.post(
            "/api/evaluate",
            data="not a json string",
            headers={**self.headers, "Content-Type": "application/json"},
        )
        self.assertEqual(resp.status_code, 422)

    def test_fallback_nonexistent_session_submission(self):
        resp = self.client.post(
            "/api/submit-test",
            json={"session_id": f"ghost_{uuid.uuid4().hex[:6]}", "user_id": self.uid, "answers": []},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 404)

    def test_fallback_duplicate_submission_handling(self):
        sid = f"sub_dup_{uuid.uuid4().hex[:6]}"
        now_utc = datetime.now(timezone.utc)
        main.db.test_sessions.insert_one({
            "session_id": sid,
            "user_id": self.uid,
            "time_limit_minutes": 120,
            "started_at": now_utc.isoformat(),
            "expires_at": (now_utc + timedelta(minutes=120)).isoformat(),
            "frontend_payload": {"session_id": sid, "questions": [{"q_index": 0, "question_type": "mcq", "question": "Q1", "options": ["A", "B"]}]},
            "evaluation_key": {"0": {"correct_answer": "A"}},
        })

        resp1 = self.client.post("/api/submit-test", json={"session_id": sid, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "A"}]}, headers=self.headers)
        self.assertEqual(resp1.status_code, 200)

        resp2 = self.client.post("/api/submit-test", json={"session_id": sid, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "A"}]}, headers=self.headers)
        self.assertEqual(resp2.status_code, 409)

    def test_fallback_syntax_error_code_evaluation(self):
        resp = self.client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": "demo_mod_1", "code": "def broken(:\n  return ?!!", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        res = resp.json()
        self.assertFalse(res["passed"])
        self.assertLessEqual(res["score"], 30)
        self.assertIn("syntax", res["feedback"].lower())
