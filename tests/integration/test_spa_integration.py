"""ResuListic Vanilla JS SPA Integration E2E Test Suite (4 Tiers, Real OTP Auth)."""

import io
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import main
from tests.conftest import authenticate_test_client

REPO_ROOT = Path(__file__).resolve().parents[2]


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


class TestResuListicSPAIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client, cls.uid, cls.csrf = authenticate_test_client("spa_int@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}

    def _create_mock_session(self, session_id: str, minutes_offset_start: int, minutes_limit: int = 120) -> dict:
        now_utc = datetime.now(timezone.utc)
        started_dt = now_utc + timedelta(minutes=minutes_offset_start)
        expires_dt = started_dt + timedelta(minutes=minutes_limit)
        started_str = started_dt.isoformat()
        expires_str = expires_dt.isoformat()

        session_doc = {
            "session_id": session_id,
            "user_id": self.uid,
            "time_limit_minutes": minutes_limit,
            "started_at": started_str,
            "expires_at": expires_str,
            "frontend_payload": {
                "session_id": session_id,
                "user_id": self.uid,
                "skills_tested": ["Python", "DSA"],
                "total_questions": 2,
                "questions": [
                    {"q_index": 0, "question_type": "mcq", "question": "Q1", "options": ["A", "B", "C", "D"]},
                    {"q_index": 1, "question_type": "mcq", "question": "Q2", "options": ["A", "B", "C", "D"]},
                ],
                "created_at": started_str,
                "time_limit_minutes": minutes_limit,
                "started_at": started_str,
                "expires_at": expires_str,
            },
            "evaluation_key": {
                "0": {"question_type": "mcq", "correct_answer": "B", "explanation": "B is correct"},
                "1": {"question_type": "mcq", "correct_answer": "C", "explanation": "C is correct"},
            },
        }
        main.db.test_sessions.insert_one(session_doc)
        return session_doc

    def test_t1_01_static_spa_route_serving(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html_content = (REPO_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        low = html_content.lower()
        self.assertIn('id="root"', html_content)
        for tok in ("#ECEAE4", "#18181B", "#FF4D00"):
            self.assertIn(tok, html_content)
        for banned in ("@babel/standalone", "react-dom", "cdn.tailwindcss.com", "rounded-full"):
            self.assertNotIn(banned, low)

    def test_t1_02_resume_upload_and_parse(self):
        test_pdf_path = REPO_ROOT / "ml-services" / "data" / "test_resumes" / "Resume_Shivansh.pdf"
        if not test_pdf_path.exists():
            test_pdf_path = REPO_ROOT / "Complete_System_Architecture.pdf"

        with open(test_pdf_path, "rb") as f:
            resp = self.client.post(
                "/api/parse-resume",
                data={"user_id": self.uid},
                files={"file": ("Resume_Shivansh.pdf", f, "application/pdf")},
                headers=self.headers,
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()["data"]
        self.assertEqual(data["_id"], self.uid)
        self.assertIn("high", data["enrichment"]["skills"])

    def test_t1_03_user_skills_retrieval(self):
        main.db.resumes.update_one(
            {"_id": self.uid},
            {"$set": {"_id": self.uid, "enrichment": {"skills": {"high": ["FastAPI", "React", "Python"], "medium": ["Docker", "Tailwind CSS"]}}}},
            upsert=True,
        )
        resp = self.client.get(f"/api/user-skills/{self.uid}")
        self.assertEqual(resp.status_code, 200)
        skills_body = resp.json()
        self.assertIn("FastAPI", skills_body["high_confidence"])
        self.assertIn("Docker", skills_body["medium_confidence"])

    @patch("skill_test.question_selector.generate_mcq_questions", side_effect=_mock_generated_mcqs)
    def test_t1_04_start_test_session_contract(self, _mock_mcqs):
        main.db.resumes.update_one(
            {"_id": self.uid},
            {"$set": {"_id": self.uid, "enrichment": {"skills": {"high": ["Python", "DSA"], "medium": ["OOP"]}}}},
            upsert=True,
        )
        resp = self.client.post(
            "/api/start-test",
            json={"user_id": self.uid, "selected_skills": ["Python", "DSA"], "mode": "mock"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        session_out = resp.json()
        self.assertEqual(session_out["total_questions"], 25)
        self.assertEqual(len(session_out["questions"]), 25)
        self.assertEqual(session_out["time_limit_minutes"], 120)
        for q in session_out["questions"][:20]:
            self.assertNotIn("correct_answer", q)

    def test_t1_05_code_evaluation_engine(self):
        resp = self.client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": "demo_mod_1", "code": "def solution():\n    return 42", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        grade = resp.json()
        self.assertIsInstance(grade["passed"], bool)
        self.assertIsInstance(grade["score"], int)

    def test_t1_06_submit_test(self):
        session_id = f"test_sess_t1_sub_{uuid.uuid4().hex[:6]}"
        self._create_mock_session(session_id, minutes_offset_start=-10, minutes_limit=120)
        resp = self.client.post(
            "/api/submit-test",
            json={"session_id": session_id, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "B"}, {"q_index": 1, "user_answer": "C"}]},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "submitted")
        self.assertFalse(resp.json()["is_expired"])

    def test_t1_07_job_domain_prediction(self):
        resp = self.client.post(
            "/api/predict-domain",
            json={"skills": ["React", "JavaScript", "HTML/CSS", "Tailwind CSS"], "mcq_score": 85.0, "coding_score": 80.0},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["primary_domain"], "Frontend Web Development")

    def test_t1_08_salary_prediction(self):
        resp = self.client.post(
            "/api/predict-salary",
            json={"skills": ["React", "JavaScript", "Docker"], "domain": "Frontend Web Development", "mcq_score": 85.0, "coding_score": 85.0, "experience_tier": "fresher"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        sal_res = resp.json()
        self.assertGreaterEqual(sal_res["predicted_lpa"], 3.0)
        self.assertLessEqual(sal_res["predicted_lpa"], 30.0)

    def test_t2_01_unsupported_upload_extension(self):
        resp = self.client.post(
            "/api/parse-resume",
            data={"user_id": self.uid},
            files={"file": ("malicious_executable.exe", io.BytesIO(b"binary payload"), "application/octet-stream")},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 400)

    def test_t2_02_timer_expiration_submitted_expired(self):
        session_id = f"test_expired_{uuid.uuid4().hex[:6]}"
        self._create_mock_session(session_id, minutes_offset_start=-130, minutes_limit=120)
        resp = self.client.post(
            "/api/submit-test",
            json={"session_id": session_id, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "B"}]},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "submitted_expired")
        self.assertTrue(resp.json()["is_expired"])

    def test_t2_03_code_syntax_error_and_empty_submission(self):
        for bad_code in ("def solve(:\n    return 42", "    \n\t  "):
            resp = self.client.post(
                "/api/evaluate",
                json={"user_id": self.uid, "question_id": "demo_mod_1", "code": bad_code, "mock": True},
                headers=self.headers,
            )
            self.assertEqual(resp.status_code, 200)
            self.assertFalse(resp.json()["passed"])
            self.assertLessEqual(resp.json()["score"], 30)

    def test_t2_07_boundary_salary_clamping_extremes(self):
        resp_min = self.client.post(
            "/api/predict-salary",
            json={"skills": [], "mcq_score": 0.0, "coding_score": 0.0, "experience_tier": "fresher"},
            headers=self.headers,
        )
        self.assertEqual(resp_min.status_code, 200)
        self.assertTrue(resp_min.json()["is_unemployed"])

        resp_max = self.client.post(
            "/api/predict-salary",
            json={"skills": ["Python", "React", "Docker", "AWS", "FastAPI", "Kubernetes", "System Design", "PostgreSQL"], "mcq_score": 100.0, "coding_score": 100.0, "experience_tier": "mid_level"},
            headers=self.headers,
        )
        self.assertEqual(resp_max.status_code, 200)
        self.assertLessEqual(resp_max.json()["predicted_lpa"], 30.0)

    def test_t3_02_deterministic_mock_evaluator_resilience(self):
        start_time = time.perf_counter()
        resp = self.client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": "demo_mod_1", "code": "def add(a, b): return a + b", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertLess((time.perf_counter() - start_time) * 1000, 500.0)
        self.assertTrue(resp.json()["passed"])

    def test_t3_03_salary_predictor_domain_auto_inference(self):
        resp_fe = self.client.post("/api/predict-salary", json={"skills": ["React", "HTML/CSS"]}, headers=self.headers)
        self.assertEqual(resp_fe.status_code, 200)
        self.assertEqual(resp_fe.json()["domain"], "Frontend Web Development")

        resp_cloud = self.client.post("/api/predict-salary", json={"skills": ["Docker", "Kubernetes", "AWS"]}, headers=self.headers)
        self.assertEqual(resp_cloud.status_code, 200)
        self.assertEqual(resp_cloud.json()["domain"], "Cloud & DevOps")

    def test_t4_08_zero_build_spa_contract(self):
        content = (REPO_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        low = content.lower()
        self.assertIn('id="root"', content)
        for banned in ("@babel/standalone", "babel.min.js", "react-dom", "react.production", "cdn.tailwindcss.com", "tailwindcss"):
            self.assertNotIn(banned, low)
        self.assertNotIn("score_percentage: 94", content)
        self.assertLess(len(content.splitlines()), 1600)
        self.assertLess(len(content.encode("utf-8")), 85000)
