"""Master 4-Tier E2E Verification Suite for ResuListic Vanilla JS SPA Integration."""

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


class TestVerifySpaIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client, cls.uid, cls.csrf = authenticate_test_client("verify_spa@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}

    @patch("skill_test.question_selector.generate_mcq_questions", side_effect=_mock_generated_mcqs)
    def test_tier_1_feature_coverage(self, _mock_mcqs):
        resp_root = self.client.get("/")
        self.assertEqual(resp_root.status_code, 200)
        html = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("root", html)

        test_pdf = PROJECT_ROOT / "ml-services" / "data" / "test_resumes" / "Resume_Shivansh.pdf"
        if not test_pdf.exists():
            test_pdf = PROJECT_ROOT / "Complete_System_Architecture.pdf"
        with open(test_pdf, "rb") as f:
            resp_upload = self.client.post(
                "/api/parse-resume",
                data={"user_id": self.uid},
                files={"file": ("Resume_Shivansh.pdf", f, "application/pdf")},
                headers=self.headers,
            )
        self.assertEqual(resp_upload.status_code, 200, resp_upload.text)
        up_data = resp_upload.json().get("data", {})
        self.assertEqual(up_data.get("_id"), self.uid)
        self.assertIn("enrichment", up_data)

        resp_sk = self.client.get(f"/api/user-skills/{self.uid}")
        self.assertEqual(resp_sk.status_code, 200)
        sk_body = resp_sk.json()
        self.assertIn("high_confidence", sk_body)
        self.assertIn("medium_confidence", sk_body)

        resp_start = self.client.post(
            "/api/start-test",
            json={"user_id": self.uid, "selected_skills": ["Python", "DSA"], "mode": "mock"},
            headers=self.headers,
        )
        self.assertEqual(resp_start.status_code, 200, resp_start.text)
        sess_out = resp_start.json()
        self.assertEqual(sess_out["total_questions"], 25)
        self.assertEqual(len(sess_out["questions"]), 25)
        self.assertEqual(sess_out["time_limit_minutes"], 120)
        for q in sess_out["questions"][:20]:
            self.assertNotIn("correct_answer", q)

        resp_eval = self.client.post(
            "/api/evaluate",
            json={"question_id": "demo_mod_1", "code": "def solve(): return 42", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp_eval.status_code, 200, resp_eval.text)
        grade = resp_eval.json()
        self.assertIsInstance(grade["passed"], bool)
        self.assertIsInstance(grade["score"], int)

        mock_sid = f"v_sub_{uuid.uuid4().hex[:6]}"
        now_utc = datetime.now(timezone.utc)
        main.db.test_sessions.insert_one({
            "session_id": mock_sid,
            "user_id": self.uid,
            "time_limit_minutes": 120,
            "started_at": (now_utc - timedelta(minutes=15)).isoformat(),
            "expires_at": (now_utc + timedelta(minutes=105)).isoformat(),
            "frontend_payload": {"session_id": mock_sid, "questions": []},
            "evaluation_key": {"0": {"correct_answer": "A"}},
        })
        resp_sub = self.client.post(
            "/api/submit-test",
            json={"session_id": mock_sid, "answers": [{"q_index": 0, "user_answer": "A"}]},
            headers=self.headers,
        )
        self.assertEqual(resp_sub.status_code, 200, resp_sub.text)
        self.assertEqual(resp_sub.json()["status"], "submitted")
        self.assertFalse(resp_sub.json()["is_expired"])

        resp_dom = self.client.post(
            "/api/predict-domain",
            json={"skills": ["React", "JavaScript", "HTML/CSS", "Tailwind CSS"], "mcq_score": 85.0, "coding_score": 80.0},
            headers=self.headers,
        )
        self.assertEqual(resp_dom.status_code, 200)
        self.assertEqual(resp_dom.json()["primary_domain"], "Frontend Web Development")

        resp_sal = self.client.post(
            "/api/predict-salary",
            json={"skills": ["React", "JavaScript", "Docker"], "domain": "Frontend Web Development", "mcq_score": 85.0, "coding_score": 85.0, "experience_tier": "fresher"},
            headers=self.headers,
        )
        self.assertEqual(resp_sal.status_code, 200)
        self.assertGreaterEqual(resp_sal.json()["predicted_lpa"], 3.0)

    def test_tier_2_boundary_corner_cases(self):
        resp_bad_ext = self.client.post(
            "/api/parse-resume",
            files={"file": ("unsupported_binary.exe", io.BytesIO(b"bad binary"), "application/octet-stream")},
            headers=self.headers,
        )
        self.assertEqual(resp_bad_ext.status_code, 400)

        exp_sid = f"v_exp_{uuid.uuid4().hex[:6]}"
        now_utc = datetime.now(timezone.utc)
        main.db.test_sessions.insert_one({
            "session_id": exp_sid,
            "user_id": self.uid,
            "time_limit_minutes": 120,
            "started_at": (now_utc - timedelta(minutes=130)).isoformat(),
            "expires_at": (now_utc - timedelta(minutes=10)).isoformat(),
            "frontend_payload": {"session_id": exp_sid, "questions": []},
            "evaluation_key": {"0": {"correct_answer": "B"}},
        })
        resp_exp = self.client.post(
            "/api/submit-test",
            json={"session_id": exp_sid, "answers": [{"q_index": 0, "user_answer": "B"}]},
            headers=self.headers,
        )
        self.assertEqual(resp_exp.status_code, 200)
        self.assertEqual(resp_exp.json()["status"], "submitted_expired")
        self.assertTrue(resp_exp.json()["is_expired"])

        syntax_resp = self.client.post(
            "/api/evaluate",
            json={"question_id": "demo_mod_1", "code": "def broken_code(:\n    return", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(syntax_resp.status_code, 200)
        self.assertFalse(syntax_resp.json()["passed"])
        self.assertLessEqual(syntax_resp.json()["score"], 30)

        empty_resp = self.client.post(
            "/api/evaluate",
            json={"question_id": "demo_mod_1", "code": "    \n\t  ", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(empty_resp.status_code, 200)
        self.assertFalse(empty_resp.json()["passed"])

        res_norm = self.client.post("/api/predict-domain", json={"skills": ["Python"], "mcq_score": 4.5}, headers=self.headers)
        self.assertEqual(res_norm.status_code, 200)
        self.assertGreaterEqual(res_norm.json()["overall_test_score"], 75.0)

        res_outlier = self.client.post("/api/predict-salary", json={"skills": ["React"], "mcq_score": -100.0, "coding_score": 300.0}, headers=self.headers)
        self.assertEqual(res_outlier.status_code, 200)
        self.assertLessEqual(res_outlier.json()["predicted_lpa"], 30.0)

        self.assertEqual(self.client.get("/api/user-skills/ghost_cand_99999").status_code, 403)
        self.assertEqual(
            self.client.post("/api/submit-test", json={"session_id": "ghost_sess_99999", "answers": []}, headers=self.headers).status_code,
            404,
        )

    def test_tier_4_spa_invariants_without_fake_scores(self):
        st_code = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("rounded-full", st_code)
        self.assertNotIn("score_percentage: 94", st_code)
        self.assertNotIn("Exceptional mastery demonstrated", st_code)
        self.assertNotIn("#080E1C", st_code)
        for tok in ("#ECEAE4", "#18181B", "#FF4D00"):
            self.assertIn(tok, st_code)
        self.assertIn('id="root"', st_code)
        self.assertIn("!results.skill_breakdown", st_code)
        self.assertIn("throw new Error", st_code)
        for api_route in (
            "/api/health",
            "/api/parse-resume",
            "/api/user-skills/",
            "/api/start-test",
            "/api/evaluate",
            "/api/submit-test",
            "/api/predict-domain",
            "/api/predict-salary",
        ):
            self.assertIn(api_route, st_code)
