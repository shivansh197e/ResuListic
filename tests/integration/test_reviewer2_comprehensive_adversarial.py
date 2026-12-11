"""Reviewer Adversarial Verification Suite (live MongoDB Atlas integration)."""

import os
import unittest
from pathlib import Path

import pytest
from bson import ObjectId
from dotenv import load_dotenv
from pymongo import MongoClient

from skill_test.ai_question_generator import generate_mcq_questions
from skill_test.code_evaluator import get_question_and_solution, mock_evaluate_code, save_submission
from skill_test.question_selector import generate_test_session

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@pytest.mark.requires_mongo
class TestReviewerComprehensiveAdversarial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        uri = os.getenv("MONGODB_URI")
        if os.getenv("RUN_LIVE_TESTS") != "1" or not uri:
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live Atlas tests.")
        cls.client = MongoClient(uri)
        cls.db = cls.client.resulistic_db
        cls.test_submission_ids = []

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "test_submission_ids", None):
            oids = [ObjectId(sid) for sid in cls.test_submission_ids if ObjectId.is_valid(sid)]
            if oids:
                cls.db.submissions.delete_many({"_id": {"$in": oids}})
        if getattr(cls, "client", None):
            cls.client.close()

    def record_sub_id(self, sid: str):
        if sid and sid not in self.test_submission_ids:
            self.test_submission_ids.append(sid)

    def test_01_total_question_and_solution_counts(self):
        total_mod = self.db.questions_moderate.count_documents({})
        total_hard = self.db.questions_hard.count_documents({})
        total_sol = self.db.solutions.count_documents({})
        self.assertEqual(total_mod, 1173)
        self.assertEqual(total_hard, 350)
        self.assertEqual(total_mod + total_hard, 1523)
        self.assertEqual(total_sol, 1523)

    def test_02_newly_ingested_datasets_counts(self):
        expected = {"OOPS": 12, "System Design": 5, "Data Science": 142, "Software Engineering": 174}
        actual_total = 0
        for skill, exp_count in expected.items():
            total_q = self.db.questions_moderate.count_documents({"skill": skill}) + self.db.questions_hard.count_documents({"skill": skill})
            sol_c = self.db.solutions.count_documents({"skill": skill})
            actual_total += total_q
            self.assertEqual(total_q, exp_count)
            self.assertEqual(sol_c, exp_count)
        self.assertEqual(actual_total, 333)

    def test_03_code_evaluation_on_newly_ingested_skills(self):
        for skill in ("OOPS", "System Design", "Data Science", "Software Engineering"):
            for coll, diff in [(self.db.questions_moderate, "moderate"), (self.db.questions_hard, "hard")]:
                sample = coll.find_one({"skill": skill})
                self.assertIsNotNone(sample)
                qid = str(sample["_id"])
                q_doc, sol_doc = get_question_and_solution(self.db, qid)
                self.assertEqual(q_doc.get("skill"), skill)
                self.assertEqual(sol_doc.get("difficulty"), diff)
                candidate_code = "def solution():\n    return 42"
                eval_res = mock_evaluate_code(code=candidate_code, problem_description=q_doc.get("description", ""), reference_solution=sol_doc["reference_solution"])
                self.assertTrue(eval_res["passed"])
                sub_id = save_submission(db=self.db, user_id=f"test_eval_{skill}_{diff}", question_id=qid, submitted_code=candidate_code, evaluation_result=eval_res)
                self.record_sub_id(sub_id)

    def test_04_ai_question_generator_empty_and_whitespace_skills(self):
        for bad_input in [[], [""], ["   "], ["\t\n"], [None]]:
            res = generate_mcq_questions(bad_input, count=5)
            self.assertEqual(len(res), 5)

    def test_05_question_selector_invalid_skill_rejection(self):
        for invalid_skills in [[], [""], ["   "], [None]]:
            with self.assertRaises(ValueError):
                generate_test_session(self.db, "u_test", invalid_skills)

    def test_06_multi_skill_session_oops_datascience_system_design(self):
        session = generate_test_session(self.db, "u_multi_1", ["OOPS", "Datascience", "System Design"])
        questions = session["frontend_payload"]["questions"]
        self.assertEqual(len(questions), 25)
        coding = [q for q in questions if q.get("question_type") == "coding"]
        self.assertEqual(len(coding), 5)
        eval_key = session["evaluation_key"]
        for cq in coding:
            ev = eval_key[str(cq["q_index"])]
            self.assertIsNotNone(self.db.solutions.find_one({"skill": ev["skill"], "index": ev["question_index"], "difficulty": ev["difficulty"]}))
