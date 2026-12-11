"""Master 4-Tier E2E Verification Suite for Code Evaluator."""

import json
import os
import time
import unittest
from datetime import datetime

import pytest
from bson import ObjectId
from dotenv import load_dotenv
from pymongo import MongoClient

from skill_test.code_evaluator import evaluate_code, get_question_and_solution, save_submission
from tests.conftest import authenticate_test_client

load_dotenv()


def get_test_db():
    uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
    if not uri:
        raise RuntimeError("MONGODB_URI environment variable not found in .env or environment.")
    client = MongoClient(uri)
    return client.resulistic_db


class MockMessage:
    def __init__(self, content: str):
        self.content = content


class MockChoice:
    def __init__(self, content: str):
        self.message = MockMessage(content)


class MockCompletionResponse:
    def __init__(self, content: str):
        self.choices = [MockChoice(content)]


class MockGroqRateLimitClient:
    """Simulates Groq API client with configurable 429 rate limit errors."""

    def __init__(self, fail_count: int = 1, success_payload: dict = None):
        self.fail_count = fail_count
        self.call_count = 0
        self.success_payload = success_payload or {
            "passed": True,
            "score": 88,
            "feedback": "Correct algorithmic solution handling edge cases.",
            "time_complexity": "O(N)",
        }
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.call_count += 1
        if self.call_count <= self.fail_count:
            err = Exception("Rate limit reached (429): TPM quota exceeded")
            err.status_code = 429
            raise err
        return MockCompletionResponse(json.dumps(self.success_payload))


@pytest.mark.requires_mongo
class TestEvaluatorSuite(unittest.TestCase):
    """Live Atlas + FastAPI OTP integration suite for code_evaluator."""

    @classmethod
    def setUpClass(cls):
        if os.getenv("RUN_LIVE_TESTS") != "1" or not (os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")):
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live Atlas evaluator suite.")
        cls.db = get_test_db()
        cls.client, cls.uid, cls.csrf = authenticate_test_client("eval_suite@example.com")

    def test_tier_1_feature_coverage(self):
        code_input = "class Solution:\n    def solve(self, x):\n        return x * 2"
        eval_result = evaluate_code(
            code=code_input,
            problem_description="Return double the input integer x.",
            reference_solution="class Solution:\n    def solve(self, x):\n        return x * 2",
            mock=True,
        )
        assert set(eval_result.keys()) == {"passed", "score", "feedback", "time_complexity"}
        assert isinstance(eval_result["passed"], bool)
        assert isinstance(eval_result["score"], int)
        assert 0 <= eval_result["score"] <= 100

        sub_id = save_submission(
            db=self.db,
            user_id=self.uid,
            question_id="test_qid_101",
            submitted_code=code_input,
            evaluation_result=eval_result,
        )
        inserted_doc = self.db.submissions.find_one({"_id": ObjectId(sub_id)})
        assert inserted_doc is not None
        assert inserted_doc["user_id"] == self.uid
        datetime.fromisoformat(inserted_doc["timestamp"].replace("Z", "+00:00"))
        self.db.submissions.delete_one({"_id": ObjectId(sub_id)})

        payload = {
            "question_id": "demo_mod_1",
            "code": "def solve(nums): return sum(nums)",
            "mock": True,
        }
        response = self.client.post("/api/evaluate", json=payload, headers={"X-CSRF-Token": self.csrf})
        assert response.status_code == 200, response.text
        body = response.json()
        for k in ("passed", "score", "feedback", "time_complexity", "submission_id"):
            assert k in body

    def test_tier_2_boundary_corner_cases(self):
        for dummy_code in ["", "   ", "pass", "\n\n"]:
            res = evaluate_code(code=dummy_code, problem_description="Solve X", reference_solution="solve()", mock=True)
            assert res["passed"] is False
            assert res["score"] <= 30

        res_syntax = evaluate_code(code="def broken_code(x:\n    return x +", problem_description="Solve X", reference_solution="solve()", mock=True)
        assert res_syntax["passed"] is False
        assert res_syntax["score"] <= 30

        for bad_id in ["non_existent_qid_99999999", "invalid_oid_!@#$%^&*", "999999999"]:
            resp = self.client.post(
                "/api/evaluate",
                json={"question_id": bad_id, "code": "def solve(): return True", "mock": True},
                headers={"X-CSRF-Token": self.csrf},
            )
            assert resp.status_code in (404, 422)

    def test_tier_3_cross_feature_combinations(self):
        res_mock = evaluate_code(code="class Solution:\n    def solve(self): return 1", problem_description="Solve", reference_solution="solve()", mock=True)
        assert set(res_mock.keys()) == {"passed", "score", "feedback", "time_complexity"}

        mock_groq_client = MockGroqRateLimitClient(fail_count=1)
        t0 = time.perf_counter()
        retry_result = evaluate_code(
            code="def solve(): return 42",
            problem_description="Return 42",
            reference_solution="def solve(): return 42",
            client=mock_groq_client,
            mock=False,
            max_retries=3,
        )
        assert mock_groq_client.call_count == 2
        assert (time.perf_counter() - t0) >= 0.4
        assert retry_result["passed"] is True

        mod_sample = self.db.questions_moderate.find_one()
        assert mod_sample is not None
        mod_q, mod_sol = get_question_and_solution(self.db, str(mod_sample["_id"]))
        assert mod_q.get("title") == mod_sample["title"]
        assert len(mod_sol["reference_solution"]) > 0

        hard_sample = self.db.questions_hard.find_one()
        assert hard_sample is not None
        hard_q, hard_sol = get_question_and_solution(self.db, str(hard_sample["_id"]))
        assert hard_q.get("title") == hard_sample["title"]
        assert len(hard_sol["reference_solution"]) > 0

        assert get_question_and_solution(self.db, "non_existent_qid_000") == ({}, {})

    def test_tier_4_real_world_scenarios(self):
        question_doc = self.db.questions_moderate.find_one({"title": {"$regex": "Two Sum", "$options": "i"}}) or self.db.questions_moderate.find_one()
        assert question_doc is not None
        solution_doc = self.db.solutions.find_one({"skill": question_doc["skill"], "index": question_doc["index"], "difficulty": "moderate"})
        assert solution_doc is not None

        resp = self.client.post(
            "/api/evaluate",
            json={"question_id": str(question_doc["_id"]), "code": solution_doc["reference_solution"], "mock": True},
            headers={"X-CSRF-Token": self.csrf},
        )
        assert resp.status_code == 200, resp.text
        resp_data = resp.json()
        assert resp_data["passed"] is True
        assert resp_data["score"] >= 80
