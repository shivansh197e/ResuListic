"""Empirical Verification and Adversarial Challenge Suite for Code Evaluator (Challenger 2)."""

import os
import time
import unittest
from datetime import datetime

import pytest
from bson import ObjectId
from dotenv import load_dotenv
from pymongo import MongoClient

from schema.question_schema import EvaluateResponse
from skill_test.code_evaluator import get_question_and_solution, save_submission
from tests.conftest import authenticate_test_client

load_dotenv()


@pytest.mark.requires_mongo
class TestChallenger2Evaluator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
        if os.getenv("RUN_LIVE_TESTS") != "1" or not uri:
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live Atlas evaluator suite.")
        cls.client = MongoClient(uri)
        cls.db = cls.client.resulistic_db
        cls.api_client, cls.uid, cls.csrf = authenticate_test_client("c2_eval@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}
        cls.inserted_sub_ids = []

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "inserted_sub_ids", None):
            valid_oids = [ObjectId(sid) for sid in cls.inserted_sub_ids if ObjectId.is_valid(sid)]
            if valid_oids:
                cls.db.submissions.delete_many({"_id": {"$in": valid_oids}})
        if getattr(cls, "client", None):
            cls.client.close()

    def record_sub_id(self, sub_id: str):
        if sub_id and sub_id not in self.inserted_sub_ids:
            self.inserted_sub_ids.append(sub_id)

    def test_01_question_resolution_moderate_collection_by_object_id(self):
        sample_mod_questions = list(self.db.questions_moderate.find().limit(10))
        self.assertGreaterEqual(len(sample_mod_questions), 1)

        for q in sample_mod_questions:
            qid_str = str(q["_id"])
            resolved_q, resolved_sol = get_question_and_solution(self.db, qid_str)
            self.assertEqual(resolved_q["_id"], q["_id"])
            self.assertEqual(resolved_q["skill"], q["skill"])
            self.assertEqual(resolved_q["index"], q["index"])
            self.assertEqual(resolved_q["title"], q["title"])
            self.assertTrue(bool(resolved_q.get("description")))
            self.assertIn("reference_solution", resolved_sol)
            self.assertGreater(len(resolved_sol["reference_solution"]), 0)
            self.assertEqual(resolved_sol.get("difficulty"), "moderate")

    def test_02_question_resolution_hard_collection_by_object_id(self):
        sample_hard_questions = list(self.db.questions_hard.find().limit(10))
        self.assertGreaterEqual(len(sample_hard_questions), 1)

        for q in sample_hard_questions:
            qid_str = str(q["_id"])
            resolved_q, resolved_sol = get_question_and_solution(self.db, qid_str)
            self.assertEqual(resolved_q["_id"], q["_id"])
            self.assertEqual(resolved_sol.get("difficulty"), "hard")
            self.assertGreater(len(resolved_sol["reference_solution"]), 0)

    def test_03_question_resolution_collision_resistance_same_index(self):
        mod_q0 = self.db.questions_moderate.find_one({"skill": "Array", "index": 0})
        hard_q0 = self.db.questions_hard.find_one({"skill": "Array", "index": 0})
        self.assertIsNotNone(mod_q0)
        self.assertIsNotNone(hard_q0)
        self.assertNotEqual(mod_q0["_id"], hard_q0["_id"])

        res_mq, res_msol = get_question_and_solution(self.db, str(mod_q0["_id"]))
        self.assertEqual(res_mq["_id"], mod_q0["_id"])
        self.assertEqual(res_msol["difficulty"], "moderate")

        res_hq, res_hsol = get_question_and_solution(self.db, str(hard_q0["_id"]))
        self.assertEqual(res_hq["_id"], hard_q0["_id"])
        self.assertEqual(res_hsol["difficulty"], "hard")
        self.assertNotEqual(res_msol["reference_solution"], res_hsol["reference_solution"])

    def test_04_question_resolution_by_integer_index(self):
        mod_q = self.db.questions_moderate.find_one({"index": 0})
        self.assertIsNotNone(mod_q)
        resolved_q, resolved_sol = get_question_and_solution(self.db, "0")
        self.assertEqual(resolved_q["index"], 0)
        self.assertGreater(len(resolved_sol["reference_solution"]), 0)

    def test_05_question_resolution_boundary_and_invalid_inputs(self):
        self.assertEqual(get_question_and_solution(self.db, str(ObjectId())), ({}, {}))
        for invalid_id in ["", "not_an_id", "!!@@##$$", "-999", "99999999", "   "]:
            self.assertEqual(get_question_and_solution(self.db, invalid_id), ({}, {}))
        self.assertEqual(get_question_and_solution(None, "some_id"), ({}, {}))
        self.assertEqual(get_question_and_solution(self.db, None), ({}, {}))

    def test_06_submissions_strict_9_fields_verification(self):
        user_id = "test_user_challenger2_fields_strict"
        qid = "test_qid_123"
        code = "def solve(): return 42"
        eval_result = {
            "passed": True,
            "score": 95,
            "feedback": "Optimal solution with O(1) space.",
            "time_complexity": "O(1)",
        }

        sub_id = save_submission(db=self.db, user_id=user_id, question_id=qid, submitted_code=code, evaluation_result=eval_result)
        self.record_sub_id(sub_id)
        self.assertTrue(ObjectId.is_valid(sub_id))

        doc = self.db.submissions.find_one({"_id": ObjectId(sub_id)})
        self.assertIsNotNone(doc)
        self.assertIsInstance(doc["user_id"], str)
        self.assertEqual(doc["user_id"], user_id)
        self.assertIsInstance(doc["question_id"], str)
        self.assertEqual(doc["question_id"], qid)
        self.assertIsInstance(doc["submitted_code"], str)
        self.assertIsInstance(doc["timestamp"], str)
        self.assertIsNotNone(datetime.fromisoformat(doc["timestamp"]).tzinfo)
        self.assertIsInstance(doc["passed"], bool)
        self.assertEqual(doc["passed"], True)
        self.assertIsInstance(doc["score"], int)
        self.assertFalse(isinstance(doc["score"], bool))
        self.assertEqual(doc["score"], 95)
        self.assertIsInstance(doc["feedback"], str)
        self.assertIsInstance(doc["time_complexity"], str)
        self.assertIsInstance(doc["evaluation"], dict)

    def test_07_submissions_diverse_payload_combinations(self):
        test_payloads = [
            {"user_id": "candidate_fail_0", "question_id": "qid_zero", "code": "syntax error :::: broken", "eval": {"passed": False, "score": 0, "feedback": "Syntax error", "time_complexity": "N/A"}, "expected_passed": False, "expected_score": 0},
            {"user_id": "candidate_perfect_100", "question_id": "qid_perfect", "code": "def solution(x): return x", "eval": {"passed": True, "score": 100, "feedback": "Flawless", "time_complexity": "O(1)"}, "expected_passed": True, "expected_score": 100},
            {"user_id": "user_🚀_🔥_你好_123", "question_id": "qid_unicode_测试", "code": "# 你好\nprint('🚀')", "eval": {"passed": True, "score": 85, "feedback": "OK", "time_complexity": "O(N)"}, "expected_passed": True, "expected_score": 85},
            {"user_id": "admin' OR '1'='1; --", "question_id": '{"$gt": ""}', "code": "class Exploit:\n    pass", "eval": {"passed": False, "score": 10, "feedback": "No", "time_complexity": "O(N)"}, "expected_passed": False, "expected_score": 10},
            {"user_id": "heavy_candidate_50kb", "question_id": "qid_large", "code": "# Large\n" + ("x = 1\n" * 5000), "eval": {"passed": True, "score": 75, "feedback": "OK", "time_complexity": "O(N)"}, "expected_passed": True, "expected_score": 75},
            {"user_id": "sparse_candidate", "question_id": "qid_sparse", "code": "def pass_code(): pass", "eval": {}, "expected_passed": False, "expected_score": 0},
        ]

        for p in test_payloads:
            sub_id = save_submission(db=self.db, user_id=p["user_id"], question_id=p["question_id"], submitted_code=p["code"], evaluation_result=p["eval"])
            self.record_sub_id(sub_id)
            saved_doc = self.db.submissions.find_one({"_id": ObjectId(sub_id)})
            self.assertIsNotNone(saved_doc)
            self.assertEqual(saved_doc["passed"], p["expected_passed"])
            self.assertEqual(saved_doc["score"], p["expected_score"])

    def test_08_fastapi_evaluate_moderate_question_success(self):
        mod_q = self.db.questions_moderate.find_one()
        self.assertIsNotNone(mod_q)
        qid_str = str(mod_q["_id"])
        mod_sol = self.db.solutions.find_one({"skill": mod_q["skill"], "index": mod_q["index"], "difficulty": "moderate"})
        self.assertIsNotNone(mod_sol)

        resp = self.api_client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": qid_str, "code": mod_sol["reference_solution"], "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        validated_response = EvaluateResponse.model_validate(resp.json())
        self.assertTrue(validated_response.passed)
        self.assertGreaterEqual(validated_response.score, 80)

    def test_09_fastapi_evaluate_hard_question_success(self):
        hard_q = self.db.questions_hard.find_one()
        self.assertIsNotNone(hard_q)
        qid_str = str(hard_q["_id"])
        hard_sol = self.db.solutions.find_one({"skill": hard_q["skill"], "index": hard_q["index"], "difficulty": "hard"})
        self.assertIsNotNone(hard_sol)

        resp = self.api_client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": qid_str, "code": hard_sol["reference_solution"], "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        validated_response = EvaluateResponse.model_validate(resp.json())
        self.assertTrue(validated_response.passed)
        self.assertGreaterEqual(validated_response.score, 80)

    def test_10_fastapi_evaluate_rejects_client_override_fields(self):
        resp = self.api_client.post(
            "/api/evaluate",
            json={
                "user_id": self.uid,
                "question_id": "custom_override_qid",
                "code": "def custom(): return 100",
                "problem_description": "Custom prompt description",
                "reference_solution": "def custom(): return 100",
                "mock": True,
            },
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 422)

    def test_11_fastapi_evaluate_error_scenarios_no_500_errors(self):
        resp_404 = self.api_client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": "completely_fake_qid_9999", "code": "def solve(): pass", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp_404.status_code, 404)

        resp_missing_code = self.api_client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": "qid_123"},
            headers=self.headers,
        )
        self.assertEqual(resp_missing_code.status_code, 422)

        resp_empty_body = self.api_client.post(
            "/api/evaluate",
            data="not valid json",
            headers={**self.headers, "Content-Type": "application/json"},
        )
        self.assertEqual(resp_empty_body.status_code, 422)

        resp_syntax = self.api_client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": "demo_mod_1", "code": "def broken(:::", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp_syntax.status_code, 200)
        self.assertFalse(resp_syntax.json()["passed"])

    def test_12_fastapi_evaluate_concurrent_stress_and_cleanup(self):
        mod_q = self.db.questions_moderate.find_one()
        qid = str(mod_q["_id"])
        for i in range(20):
            resp = self.api_client.post(
                "/api/evaluate",
                json={"user_id": self.uid, "question_id": qid, "code": f"# Iter {i}\ndef solve(): return {i}", "mock": True},
                headers=self.headers,
            )
            self.assertEqual(resp.status_code, 200, f"Request {i} failed at {time.time()}: {resp.text}")
