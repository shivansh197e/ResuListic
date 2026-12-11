"""Empirical Adversarial Verification Suite for question_selector, take_test, and circular_tracker."""

import os
import re
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path

import pytest
from dotenv import load_dotenv
from pymongo import MongoClient

from skill_test.circular_tracker import get_hard_questions, get_user_test_count
from skill_test.question_selector import _build_skill_regex, _distribute, _expand_skill, generate_test_session

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


class TestSkillExpansionAndDistribution(unittest.TestCase):
    """Tier 1: Taxonomy Expansion & Distribution Unit Mechanics."""

    def test_expand_skill_dsa(self):
        cands = _expand_skill("DSA")
        self.assertIn("DSA", cands)
        self.assertIn("Array", cands)
        self.assertIn("Dynamic Programming", cands)
        self.assertIn("Graph", cands)
        self.assertGreater(len(cands), 10)

    def test_expand_skill_case_insensitive_dsa(self):
        cands = _expand_skill("dsa")
        self.assertIn("dsa", cands)
        self.assertIn("Array", cands)
        self.assertIn("String", cands)

    def test_expand_skill_oops_alias(self):
        cands = _expand_skill("OOPS")
        self.assertIn("OOPS", cands)
        self.assertIn("Inheritance", cands)
        self.assertIn("Polymorphism", cands)

    def test_expand_skill_system_design(self):
        cands = _expand_skill("System Design")
        self.assertIn("System Design", cands)
        self.assertIn("Microservices", cands)
        self.assertIn("Caching", cands)

    def test_expand_skill_unknown_fallback(self):
        self.assertEqual(_expand_skill("NonExistentSkillXYZ"), ["NonExistentSkillXYZ"])

    def test_expand_skill_empty(self):
        self.assertEqual(_expand_skill(""), [])
        self.assertEqual(_expand_skill(None), [])

    def test_build_skill_regex(self):
        pattern = _build_skill_regex(["DSA", "Array", "C++"])
        self.assertTrue(re.match(pattern, "dsa", re.IGNORECASE))
        self.assertTrue(re.match(pattern, "ARRAY", re.IGNORECASE))
        self.assertTrue(re.match(pattern, "C++", re.IGNORECASE))
        self.assertFalse(re.match(pattern, "Java", re.IGNORECASE))
        self.assertEqual(_build_skill_regex([]), "^$")

    def test_distribute_arithmetic(self):
        self.assertEqual(_distribute(["DSA"], 3), {"DSA": 3})
        d2 = _distribute(["DSA", "Python"], 3)
        self.assertEqual(d2, {"DSA": 2, "Python": 1})
        d3 = _distribute(["A", "B", "C"], 2)
        self.assertEqual(d3, {"A": 1, "B": 1, "C": 0})
        self.assertEqual(_distribute([], 5), {})


@pytest.mark.requires_mongo
class TestLiveDBQuestionSelection(unittest.TestCase):
    """Tier 2: Live Database Session Generation Across Diverse Skills."""

    @classmethod
    def setUpClass(cls):
        uri = os.getenv("MONGODB_URI")
        if os.getenv("RUN_LIVE_TESTS") != "1" or not uri:
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live DB tests.")
        cls.client = MongoClient(uri)
        cls.db = cls.client.resulistic_db
        cls.test_users = []

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "test_users", None):
            cls.db.user_test_state.delete_many({"_id.user_id": {"$in": cls.test_users}})
        if getattr(cls, "client", None):
            cls.client.close()

    def _generate_and_validate(self, skill_input, user_id):
        self.test_users.append(user_id)
        session = generate_test_session(self.db, user_id, skill_input)
        payload = session["frontend_payload"]
        eval_key = session["evaluation_key"]

        self.assertEqual(payload["user_id"], user_id)
        self.assertEqual(payload["total_questions"], 25)
        self.assertEqual(len(payload["questions"]), 25)
        self.assertEqual(len(eval_key), 25)

        for idx in range(20):
            q = payload["questions"][idx]
            self.assertEqual(q["question_type"], "mcq")
            self.assertEqual(q["difficulty"], "easy")
            self.assertEqual(len(q["options"]), 4)
            self.assertIn("correct_answer", eval_key[str(idx)])

        for idx in range(20, 23):
            q = payload["questions"][idx]
            self.assertEqual(q["question_type"], "coding")
            self.assertEqual(q["difficulty"], "moderate")

        for idx in range(23, 25):
            q = payload["questions"][idx]
            self.assertEqual(q["question_type"], "coding")
            self.assertEqual(q["difficulty"], "hard")

        return payload, eval_key

    def test_session_umbrella_dsa(self):
        self._generate_and_validate(["DSA"], "emp_challenger_dsa")

    def test_session_umbrella_lowercase_dsa(self):
        self._generate_and_validate(["dsa"], "emp_challenger_dsa_lower")

    def test_session_umbrella_oop(self):
        self._generate_and_validate(["OOP"], "emp_challenger_oop")

    def test_session_umbrella_oops_alias(self):
        self._generate_and_validate(["OOPS"], "emp_challenger_oops")

    def test_session_umbrella_system_design(self):
        self._generate_and_validate(["System Design"], "emp_challenger_sysdes")

    def test_session_umbrella_python(self):
        self._generate_and_validate(["Python"], "emp_challenger_python")

    def test_session_multi_skills(self):
        self._generate_and_validate(["DSA", "Python"], "emp_challenger_multi")

    def test_session_unknown_skill_backfills_gracefully(self):
        payload, _ = self._generate_and_validate(["SkillXYZNonExistent"], "emp_challenger_fallback")
        self.assertEqual(payload["total_questions"], 25)

    def test_session_empty_skills_raises_value_error(self):
        with self.assertRaises(ValueError):
            generate_test_session(self.db, "emp_challenger_empty", [])


@pytest.mark.requires_mongo
class TestReferenceSolutionLookup(unittest.TestCase):
    """Tier 3: Verification of Reference Solution Pairing in db.solutions."""

    @classmethod
    def setUpClass(cls):
        uri = os.getenv("MONGODB_URI")
        if os.getenv("RUN_LIVE_TESTS") != "1" or not uri:
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live DB tests.")
        cls.client = MongoClient(uri)
        cls.db = cls.client.resulistic_db
        cls.test_users = []

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "test_users", None):
            cls.db.user_test_state.delete_many({"_id.user_id": {"$in": cls.test_users}})
        if getattr(cls, "client", None):
            cls.client.close()

    def test_take_test_reference_solution_lookup_fidelity(self):
        user_id = "emp_challenger_ref_sol"
        self.test_users.append(user_id)
        for skill in ["DSA", "dsa", "OOP", "OOPS", "System Design", "Python"]:
            session = generate_test_session(self.db, user_id, [skill])
            questions = session["frontend_payload"]["questions"]
            eval_key = session["evaluation_key"]
            coding_questions = [q for q in questions if q.get("question_type") == "coding"]
            self.assertEqual(len(coding_questions), 5)
            for cq in coding_questions:
                ev_data = eval_key[str(cq["q_index"])]
                sol_doc = self.db.solutions.find_one({
                    "skill": ev_data.get("skill"),
                    "index": ev_data.get("question_index"),
                    "difficulty": ev_data.get("difficulty"),
                })
                self.assertIsNotNone(sol_doc)
                self.assertGreater(len(sol_doc["reference_solution"].strip()), 5)


@pytest.mark.requires_mongo
class TestCircularTrackerModulo(unittest.TestCase):
    """Tier 4: Empirical Circular Pointer Modulo Mechanics & Persistence."""

    @classmethod
    def setUpClass(cls):
        uri = os.getenv("MONGODB_URI")
        if os.getenv("RUN_LIVE_TESTS") != "1" or not uri:
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live DB tests.")
        cls.client = MongoClient(uri)
        cls.db = cls.client.resulistic_db
        cls.test_user = "emp_challenger_circular_tester"

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "db", None):
            cls.db.user_test_state.delete_many({"_id.user_id": {"$regex": "^emp_challenger_circular_"}})
        if getattr(cls, "client", None):
            cls.client.close()

    def test_circular_progression_and_isolation(self):
        u1 = "emp_challenger_circular_u1"
        u2 = "emp_challenger_circular_u2"
        skill = "Array"
        self.db.user_test_state.delete_many({"_id.user_id": {"$in": [u1, u2]}})
        get_hard_questions(self.db, u1, skill, count=2)
        get_hard_questions(self.db, u1, skill, count=2)
        get_hard_questions(self.db, u2, skill, count=2)
        self.assertEqual(get_user_test_count(self.db, u1, skill), 2)
        self.assertEqual(get_user_test_count(self.db, u2, skill), 1)


@pytest.mark.requires_mongo
class TestTakeTestCLIExecution(unittest.TestCase):
    """Tier 5: CLI Subprocess Execution and Pipe Ingestion Testing."""

    @classmethod
    def setUpClass(cls):
        if os.getenv("RUN_LIVE_TESTS") != "1" or not os.getenv("MONGODB_URI"):
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live CLI tests.")
        cls.python_exe = sys.executable
        cls.take_test_path = str(PROJECT_ROOT / "take_test.py")

    def _run_cli(self, args, input_data=None, timeout=75):
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run(
            [self.python_exe, self.take_test_path] + args,
            input=input_data,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            cwd=str(PROJECT_ROOT),
            env=env,
            timeout=timeout,
        )

    def test_cli_generate_only_dsa(self):
        proc = self._run_cli(["--skill", "DSA", "--user-id", "cli_test_1", "--generate-only"])
        self.assertEqual(proc.returncode, 0, f"{proc.stderr} {datetime.now().isoformat()}")
        self.assertIn("[SUCCESS] Test session generated successfully.", proc.stdout)
