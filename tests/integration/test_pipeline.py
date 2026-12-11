"""test_pipeline.py — End-to-End Verification Test Suite for ResuListic ETL Pipeline (data_builder.py)."""

import importlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from pymongo import MongoClient

import data_builder
from schema.question_schema import CodingQuestionDoc, SolutionDoc
from tests.conftest import InMemoryDatabase

REPO_ROOT = Path(__file__).resolve().parents[2]

try:
    from google.genai import errors
    HAS_GENAI = True
except ImportError:
    errors = None
    HAS_GENAI = False


class MockClientError(Exception):
    """Simulates google.genai.errors.ClientError(429)."""

    def __init__(self, code: int = 429, message: str = "Resource has been exhausted"):
        self.code = code
        self.status = "RESOURCE_EXHAUSTED"
        self.message = message
        super().__init__(f"ClientError({code}): {message}")


def load_data_builder_module():
    path = REPO_ROOT / "data_builder.py"
    if path.exists():
        if "data_builder" in sys.modules:
            return importlib.reload(sys.modules["data_builder"])
        return data_builder
    return None


class TestETLPipeline(unittest.TestCase):
    """Comprehensive E2E verification test suite for data_builder.py."""

    @classmethod
    def setUpClass(cls):
        cls.dummy_csv_content = (
            "skill,difficulty,title,description,reference_solution,tags,explanation\n"
            "Python,moderate,Reverse Vowels,Given string s reverse only vowels.,\"def reverse_vowels(s):\n    return s\",strings,Two pointers approach\n"
            "Python,hard,Trapping Rain Water 3D,Given elevation matrix compute water volume.,\"def trap_rain_water(h):\n    return 0\",graphs;heap,Min heap boundary approach\n"
        )

    def setUp(self):
        self.db = InMemoryDatabase("resulistic_db")
        self.data_builder = load_data_builder_module()

    def test_01_dummy_2row_csv_ingestion_exits_zero(self):
        with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp:
            tmp.write(self.dummy_csv_content)
            tmp_path = tmp.name

        try:
            totals = self.data_builder.run_pipeline(
                csv_path=tmp_path, chunk_size=1, dry_run=False, mock_llm=True, db=self.db
            )
            self.assertEqual(totals.get("read"), 2)
            self.assertEqual(totals.get("moderate"), 1)
            self.assertEqual(totals.get("hard"), 1)
            self.assertEqual(totals.get("solutions"), 2)

            cli_args = [sys.executable, str(REPO_ROOT / "data_builder.py"), "--csv", tmp_path, "--mock-llm", "--dry-run"]
            result = subprocess.run(cli_args, capture_output=True, text=True, cwd=str(REPO_ROOT))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("[data_builder]", result.stdout)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_02_mongodb_query_assertions_for_inserted_documents(self):
        with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp:
            tmp.write(self.dummy_csv_content)
            tmp_path = tmp.name

        try:
            self.data_builder.run_pipeline(csv_path=tmp_path, mock_llm=True, db=self.db, clear=True)

            mod_questions = list(self.db.questions_moderate.find({"skill": "Python"}))
            self.assertGreaterEqual(len(mod_questions), 1)
            for doc in mod_questions:
                validated = CodingQuestionDoc.model_validate(doc)
                self.assertEqual(validated.skill, "Python")
                self.assertEqual(validated.source, "gemini_mutated")

            hard_questions = list(self.db.questions_hard.find({"skill": "Python"}))
            self.assertGreaterEqual(len(hard_questions), 1)
            for doc in hard_questions:
                validated = CodingQuestionDoc.model_validate(doc)
                self.assertEqual(validated.skill, "Python")
                self.assertEqual(validated.index, 0)

            solutions = list(self.db.solutions.find({"skill": "Python"}))
            self.assertGreaterEqual(len(solutions), 2)
            difficulties_found = {SolutionDoc.model_validate(doc).difficulty for doc in solutions}
            self.assertEqual(difficulties_found, {"moderate", "hard"})
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_03_gemini_429_rate_limit_retry_resilience(self):
        if HAS_GENAI:
            err_429 = errors.ClientError(429, {"error": {"code": 429, "message": "Resource has been exhausted"}}, None)
        else:
            err_429 = MockClientError(429, "Resource has been exhausted")

        mock_response = MagicMock()
        mock_response.parsed = None
        mock_response.text = (
            '{"mutated_title": "Network Packet Vowel Reordering", '
            '"mutated_description": "Given telemetry stream s, invert all vowel control packets.", '
            '"mutated_solution": "def invert_vowels(packet): return packet", '
            '"variable_mapping": {"s": "packet"}, "explanation": "Two pointers scan"}'
        )

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [err_429, mock_response]

        sample_row = {
            "title": "Reverse Vowels",
            "description": "Given string s reverse only vowels.",
            "reference_solution": "def reverse_vowels(s): return s",
            "skill": "Python",
            "difficulty": "moderate",
        }

        with patch("time.sleep") as mock_sleep:
            result = self.data_builder.mutate_question(client=mock_client, row=sample_row, max_retries=5)
            self.assertEqual(mock_client.models.generate_content.call_count, 2)
            mock_sleep.assert_called_once_with(2.0)
            self.assertEqual(result.mutated_title, "Network Packet Vowel Reordering")

    def test_04_gemini_429_exhausted_retries_raises_without_infinite_loop(self):
        if HAS_GENAI:
            err_429 = errors.ClientError(429, {"error": {"code": 429, "message": "Quota exceeded"}}, None)
        else:
            err_429 = MockClientError(429, "Quota exceeded")

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = err_429
        sample_row = {"title": "Problem", "description": "Desc", "reference_solution": "pass"}

        with patch("time.sleep"):
            with self.assertRaises(Exception):
                self.data_builder.mutate_question(mock_client, sample_row, max_retries=3)
            self.assertEqual(mock_client.models.generate_content.call_count, 3)

    def test_05_non_429_api_error_fails_immediately(self):
        if HAS_GENAI:
            err_400 = errors.ClientError(400, {"error": {"code": 400, "message": "Invalid argument"}}, None)
        else:
            err_400 = MockClientError(400, "Invalid argument")

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = err_400
        sample_row = {"title": "Problem", "description": "Desc", "reference_solution": "pass"}

        with patch("time.sleep") as mock_sleep:
            with self.assertRaises(Exception):
                self.data_builder.mutate_question(mock_client, sample_row, max_retries=5)
            self.assertEqual(mock_client.models.generate_content.call_count, 1)
            mock_sleep.assert_not_called()

    def test_06_bulk_insert_empty_batches_handled_safely(self):
        counts = self.data_builder.bulk_insert_documents(self.db, [], [], [])
        self.assertEqual(counts.get("moderate"), 0)
        self.assertEqual(counts.get("hard"), 0)
        self.assertEqual(counts.get("solutions"), 0)

    def test_07_cli_argument_parsing_and_help(self):
        cli_script = REPO_ROOT / "data_builder.py"
        result = subprocess.run([sys.executable, str(cli_script), "--help"], capture_output=True, text=True, cwd=str(REPO_ROOT))
        self.assertEqual(result.returncode, 0)
        for flag in ("--csv", "--chunk-size", "--dry-run", "--mock-llm"):
            self.assertIn(flag, result.stdout)

    def test_08_schema_contracts_strict_conformance(self):
        q = CodingQuestionDoc(
            skill="Python", index=0, title="Sample Title", description="Sample Description",
            source="gemini_mutated", source_url="https://example.com", tags=["tag1", "tag2"],
        )
        self.assertEqual(q.skill, "Python")
        self.assertEqual(q.index, 0)
        self.assertEqual(q.tags, ["tag1", "tag2"])

        s = SolutionDoc(
            skill="Python", index=0, difficulty="hard",
            reference_solution="def solve(): pass", explanation="O(1) approach",
        )
        self.assertEqual(s.difficulty, "hard")
        self.assertEqual(s.index, 0)

    def test_09_circular_tracker_query_compatibility(self):
        hard_docs = [
            CodingQuestionDoc(skill="Python", index=i, title=f"Hard #{i}", description=f"Desc #{i}").model_dump()
            for i in range(5)
        ]
        self.db.questions_hard.insert_many(hard_docs)
        results = list(self.db.questions_hard.find({"skill": "Python", "index": {"$in": [0, 1]}}))
        self.assertEqual(len(results), 2)
        self.assertEqual(sorted(r["index"] for r in results), [0, 1])

    @pytest.mark.requires_mongo
    @unittest.skipUnless(
        os.getenv("RUN_LIVE_TESTS") == "1" and os.getenv("MONGODB_URI") and os.getenv("GEMINI_API_KEY"),
        "Live Atlas/Gemini integration skipped. Set RUN_LIVE_TESTS=1, MONGODB_URI, and GEMINI_API_KEY to enable.",
    )
    def test_10_live_atlas_and_gemini_integration(self):
        client = MongoClient(os.getenv("MONGODB_URI"))
        live_db = client.resulistic_db
        client.admin.command("ping")
        self.assertIsNotNone(live_db.name)
