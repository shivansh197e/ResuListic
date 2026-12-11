"""Dedicated Empirical Adversarial Verification Suite for question_selector, take_test, and circular_tracker."""

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

import pytest
from dotenv import load_dotenv
from pymongo import MongoClient

from extraction.skill_taxonomy import get_subtopics
from skill_test.circular_tracker import get_hard_questions
from skill_test.question_selector import _build_skill_regex, _expand_skill, generate_test_session

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


class TestUmbrellaSkillExpansion(unittest.TestCase):
    """Tier 1: Umbrella Skill Expansion & Algorithmic Subtopic Verification."""

    def test_expand_skill_dsa(self):
        cands = _expand_skill("DSA")
        self.assertIn("DSA", cands)
        for expected in ["Array", "Dynamic Programming", "Tree", "Graph", "Linked List"]:
            self.assertIn(expected, cands)

    def test_expand_skill_case_insensitive_dsa(self):
        cands = _expand_skill("dsa")
        self.assertIn("dsa", cands)
        self.assertIn("Array", cands)
        self.assertIn("String", cands)

    def test_expand_skill_oop_and_oops(self):
        cands_oop = _expand_skill("OOP")
        self.assertIn("OOP", cands_oop)
        self.assertIn("Inheritance", cands_oop)
        self.assertIn("Polymorphism", cands_oop)

        cands_oops = _expand_skill("OOPS")
        self.assertIn("OOPS", cands_oops)
        self.assertIn("Inheritance", cands_oops)

    def test_expand_skill_system_design(self):
        cands = _expand_skill("System Design")
        for expected in ["System Design", "Microservices", "Load Balancing", "Caching"]:
            self.assertIn(expected, cands)

    def test_build_regex_escapes_and_matches(self):
        pat = _build_skill_regex(["C++", "DSA", "Array"])
        self.assertTrue(re.match(pat, "c++", re.IGNORECASE))
        self.assertTrue(re.match(pat, "DSA", re.IGNORECASE))
        self.assertTrue(re.match(pat, "ARRAY", re.IGNORECASE))
        self.assertFalse(re.match(pat, "Python", re.IGNORECASE))


@pytest.mark.requires_mongo
class TestLiveDBQuestionSelection(unittest.TestCase):
    """Tier 2: Live Database Session Generation Across Diverse Umbrella Skills."""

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

    def _verify_session(self, skill_input, user_id):
        self.test_users.append(user_id)
        session = generate_test_session(self.db, user_id, skill_input)
        payload = session["frontend_payload"]
        eval_key = session["evaluation_key"]

        self.assertEqual(payload["user_id"], user_id)
        self.assertEqual(payload["skills_tested"], skill_input)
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
            self.assertIn("question_index", eval_key[str(idx)])

        for idx in range(23, 25):
            q = payload["questions"][idx]
            self.assertEqual(q["question_type"], "coding")
            self.assertEqual(q["difficulty"], "hard")
            self.assertIn("question_index", eval_key[str(idx)])

        return payload, eval_key

    def test_selection_dsa_umbrella_subtopic_verification(self):
        payload, _ = self._verify_session(["DSA"], "challenger_r_dsa")
        dsa_subtopics = {s.lower() for s in get_subtopics("DSA")}
        coding_questions = [q for q in payload["questions"] if q["question_type"] == "coding"]
        self.assertEqual(len(coding_questions), 5)
        for q in coding_questions:
            skill = q["skill"].lower()
            self.assertTrue((skill == "dsa") or (skill in dsa_subtopics))

    def test_selection_dsa_lowercase(self):
        self._verify_session(["dsa"], "challenger_r_dsa_lower")

    def test_selection_oop(self):
        self._verify_session(["OOP"], "challenger_r_oop")

    def test_selection_oops(self):
        self._verify_session(["OOPS"], "challenger_r_oops")

    def test_selection_system_design(self):
        self._verify_session(["System Design"], "challenger_r_sysdes")


@pytest.mark.requires_mongo
class TestReferenceSolutionLookup(unittest.TestCase):
    """Tier 3: Reference Solution Lookups in db.solutions for Selected Questions."""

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

    def test_solution_lookups_for_selected_questions(self):
        user_id = "challenger_r_sol_lookup"
        self.test_users.append(user_id)
        for skill in ["DSA", "dsa", "OOP", "OOPS", "System Design"]:
            session = generate_test_session(self.db, user_id, [skill])
            questions = session["frontend_payload"]["questions"]
            eval_key = session["evaluation_key"]
            coding_qs = [q for q in questions if q.get("question_type") == "coding"]
            self.assertEqual(len(coding_qs), 5)
            for cq in coding_qs:
                ev = eval_key[str(cq["q_index"])]
                sol_doc = self.db.solutions.find_one({
                    "skill": ev.get("skill"),
                    "index": ev.get("question_index"),
                    "difficulty": ev.get("difficulty"),
                })
                self.assertIsNotNone(sol_doc)
                self.assertGreater(len(sol_doc["reference_solution"].strip()), 0)


@pytest.mark.requires_mongo
class TestCircularTrackerStatePersistence(unittest.TestCase):
    """Tier 4: Circular Tracker State Persistence in MongoDB Atlas."""

    @classmethod
    def setUpClass(cls):
        uri = os.getenv("MONGODB_URI")
        if os.getenv("RUN_LIVE_TESTS") != "1" or not uri:
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live DB tests.")
        cls.client = MongoClient(uri)
        cls.db = cls.client.resulistic_db
        cls.user_id = "challenger_r_circ_user"

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "db", None):
            cls.db.user_test_state.delete_many({"_id.user_id": {"$regex": "^challenger_r_circ_"}})
        if getattr(cls, "client", None):
            cls.client.close()

    def test_circular_pointer_persistence_and_advancement(self):
        skill = "Array"
        pool_size = self.db.questions_hard.count_documents({"skill": skill})
        self.assertGreater(pool_size, 0)

        state_key = {"user_id": self.user_id, "skill": skill}
        self.db.user_test_state.delete_one({"_id": state_key})

        self.assertEqual(len(get_hard_questions(self.db, self.user_id, skill, count=2)), 2)
        s1 = self.db.user_test_state.find_one({"_id": state_key})
        ptr1 = s1["hard_pointer"]

        self.assertEqual(len(get_hard_questions(self.db, self.user_id, skill, count=2)), 2)
        s2 = self.db.user_test_state.find_one({"_id": state_key})
        self.assertEqual(s2["hard_pointer"], (ptr1 + 2) % pool_size)

    def test_wrap_around_boundary(self):
        skill = "Array"
        pool_size = self.db.questions_hard.count_documents({"skill": skill})
        wrap_user = "challenger_r_circ_wrap"
        state_key = {"user_id": wrap_user, "skill": skill}
        self.db.user_test_state.update_one(
            {"_id": state_key}, {"$set": {"hard_pointer": pool_size - 1, "test_count": 10}}, upsert=True
        )
        get_hard_questions(self.db, wrap_user, skill, count=2)
        s = self.db.user_test_state.find_one({"_id": state_key})
        self.assertEqual(s["hard_pointer"], (pool_size - 1 + 2) % pool_size)
        self.assertEqual(s["test_count"], 11)


@pytest.mark.requires_mongo
class TestTakeTestCLIExecution(unittest.TestCase):
    """Tier 5: CLI Execution Modes of take_test.py."""

    @classmethod
    def setUpClass(cls):
        if os.getenv("RUN_LIVE_TESTS") != "1" or not os.getenv("MONGODB_URI"):
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live CLI tests.")
        cls.python_exe = sys.executable
        cls.take_test_path = str(PROJECT_ROOT / "take_test.py")

    def _run(self, args, input_data=None, timeout=75):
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
            timeout=timeout,
            env=env,
        )

    def test_generate_only_dsa(self):
        proc = self._run(["--skill", "DSA", "--user-id", "cli_test_dsa", "--generate-only"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[SUCCESS] Test session generated successfully.", proc.stdout)

    def test_piped_interactive_execution(self):
        proc = self._run([], input_data="cli_pipe_user\nDSA\nA\nB\n", timeout=75)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("TEST COMPLETE!", proc.stdout)
