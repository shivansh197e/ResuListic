"""Comprehensive Automated Verification Suite for Dynamic Integration Remediation."""

import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import main
from schema.question_schema import (
    AnswerSubmission,
    EvaluateRequest,
    PredictDomainRequest,
    PredictSalaryRequest,
    StartTestRequest,
    TestSubmissionRequest,
)
from tests.conftest import authenticate_test_client

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestDynamicPipelineRemediation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client, cls.uid, cls.csrf = authenticate_test_client("dyn_pipe@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}

    def _create_session(self, session_id: str, skills: list, answers_key: dict):
        now_utc = datetime.now(timezone.utc)
        started_str = now_utc.isoformat()
        expires_str = (now_utc + timedelta(minutes=120)).isoformat()

        doc = {
            "session_id": session_id,
            "user_id": self.uid,
            "time_limit_minutes": 120,
            "started_at": started_str,
            "expires_at": expires_str,
            "skills_tested": skills,
            "frontend_payload": {
                "session_id": session_id,
                "user_id": self.uid,
                "skills_tested": skills,
                "total_questions": len(answers_key),
                "questions": [
                    {"q_index": int(k), "skill": v.get("skill", skills[0]), "question_type": "mcq"}
                    for k, v in answers_key.items()
                ],
                "created_at": started_str,
                "time_limit_minutes": 120,
                "started_at": started_str,
                "expires_at": expires_str,
            },
            "evaluation_key": answers_key,
        }
        main.test_sessions_collection.insert_one(doc)
        return doc

    def test_r1_01_predict_domain_camelcase_and_snakecase(self):
        req_camel = PredictDomainRequest.model_validate({
            "userId": "usr_c1", "skills": ["React", "TypeScript"],
            "resumeText": "Experienced frontend engineer", "mcqScore": 92.5, "codingScore": 88.0,
        })
        self.assertEqual(req_camel.user_id, "usr_c1")
        self.assertEqual(req_camel.mcq_score, 92.5)
        self.assertEqual(req_camel.coding_score, 88.0)

        req_snake = PredictDomainRequest.model_validate({
            "user_id": "usr_s1", "skills": ["React", "TypeScript"],
            "resume_text": "Experienced frontend engineer", "mcq_score": 92.5, "coding_score": 88.0,
        })
        self.assertEqual(req_snake.user_id, "usr_s1")

    def test_r1_02_predict_salary_camelcase_and_snakecase(self):
        sal_camel = PredictSalaryRequest.model_validate({
            "userId": "usr_sal_c", "skills": ["Docker", "Kubernetes"],
            "domain": "Cloud & DevOps", "mcqScore": 86.0, "codingScore": 91.0, "experienceTier": "mid_level",
        })
        self.assertEqual(sal_camel.user_id, "usr_sal_c")
        self.assertEqual(sal_camel.experience_tier, "mid_level")

    def test_r1_03_submission_and_eval_schema_aliases(self):
        sub = AnswerSubmission.model_validate({"sessionId": "sess_123", "userId": "usr_456", "answers": [{"q_index": 0, "user_answer": "B"}]})
        self.assertEqual(sub.session_id, "sess_123")
        self.assertIs(TestSubmissionRequest, AnswerSubmission)

        start = StartTestRequest.model_validate({"userId": "usr_789", "selectedSkills": ["Python", "FastAPI"]})
        self.assertEqual(start.selected_skills, ["Python", "FastAPI"])

        ev = EvaluateRequest.model_validate({"userId": "usr_ev", "questionId": "q_01", "code": "print('hello')"})
        self.assertEqual(ev.question_id, "q_01")

    def test_r1_04_api_predict_endpoints_with_camelcase(self):
        camel_payload = {"userId": self.uid, "skills": ["React", "JavaScript"], "mcqScore": 94.0, "codingScore": 96.0}
        res_domain = self.client.post("/api/predict-domain", json=camel_payload, headers=self.headers)
        self.assertEqual(res_domain.status_code, 200)
        self.assertEqual(res_domain.json()["overall_test_score"], 95.2)

        camel_salary_payload = {
            "userId": self.uid, "skills": ["React", "JavaScript"], "domain": "Frontend Web Development",
            "mcqScore": 94.0, "codingScore": 96.0, "experienceTier": "fresher",
        }
        res_salary = self.client.post("/api/predict-salary", json=camel_salary_payload, headers=self.headers)
        self.assertEqual(res_salary.status_code, 200)
        self.assertEqual(res_salary.json()["overall_test_score"], 95.2)

    def test_r2_01_static_index_dynamic_chaining(self):
        html = (REPO_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("api.predictDomain", html)
        self.assertIn("api.predictSalary", html)
        self.assertNotIn("Promise.all", html)
        self.assertIn("await api.predictDomain", html)
        self.assertIn("await fetchSalary", html)
        self.assertIn("S.domainData?.primary_domain", html)

    def test_r3_01_submit_test_returns_all_required_fields(self):
        session_id = f"sess_r3_synth_{uuid.uuid4().hex[:6]}"
        self._create_session(
            session_id,
            skills=["Python", "DSA"],
            answers_key={
                "0": {"question_type": "mcq", "correct_answer": "B", "skill": "Python"},
                "1": {"question_type": "mcq", "correct_answer": "C", "skill": "DSA"},
            },
        )
        sub_resp = self.client.post(
            "/api/submit-test",
            json={"session_id": session_id, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "B"}, {"q_index": 1, "user_answer": "C"}]},
            headers=self.headers,
        )
        self.assertEqual(sub_resp.status_code, 200)
        body = sub_resp.json()
        self.assertEqual(body["status"], "submitted")
        self.assertEqual(body["correct_answers"], 2)
        self.assertIsInstance(body["skill_breakdown"], list)
        skills_in_breakdown = [item["skill"] for item in body["skill_breakdown"]]
        self.assertIn("Python", skills_in_breakdown)
        self.assertIn("DSA", skills_in_breakdown)

    def test_r3_03_zero_score_handling_in_frontend_no_fake_94(self):
        html = (REPO_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("results.score ?? results.score_percentage ?? 0", html)
        self.assertNotIn("res.score || 94", html)
        self.assertNotIn("results.score || 94", html)
        self.assertNotIn("score_percentage: 94", html)

    def test_r4_01_full_live_dynamic_journey(self):
        session_id = f"sess_e2e_{uuid.uuid4().hex[:6]}"
        self._create_session(
            session_id,
            skills=["Docker", "Kubernetes", "AWS"],
            answers_key={
                "0": {"question_type": "mcq", "correct_answer": "A", "skill": "Docker"},
                "1": {"question_type": "mcq", "correct_answer": "A", "skill": "Kubernetes"},
            },
        )
        sub_resp = self.client.post(
            "/api/submit-test",
            json={"session_id": session_id, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "A"}, {"q_index": 1, "user_answer": "A"}]},
            headers=self.headers,
        )
        self.assertEqual(sub_resp.status_code, 200)
        sub_data = sub_resp.json()

        domain_resp = self.client.post(
            "/api/predict-domain",
            json={"user_id": self.uid, "skills": ["Docker", "Kubernetes", "AWS"], "mcq_score": sub_data["score"], "coding_score": sub_data["score"]},
            headers=self.headers,
        )
        self.assertEqual(domain_resp.status_code, 200)
        primary_domain = domain_resp.json()["primary_domain"]
        self.assertEqual(primary_domain, "Cloud & DevOps")

        salary_resp = self.client.post(
            "/api/predict-salary",
            json={"user_id": self.uid, "skills": ["Docker", "Kubernetes", "AWS"], "domain": primary_domain, "mcq_score": sub_data["score"], "coding_score": sub_data["score"], "experience_tier": "fresher"},
            headers=self.headers,
        )
        self.assertEqual(salary_resp.status_code, 200)
        self.assertEqual(salary_resp.json()["domain"], "Cloud & DevOps")
