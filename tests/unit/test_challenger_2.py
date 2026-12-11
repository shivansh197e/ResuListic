"""Empirical Verification and Adversarial Challenge Suite for data_builder and circular_tracker."""

import csv
import os
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import patch

import data_builder
from schema.question_schema import CodingQuestionDoc, SolutionDoc
from skill_test import data_builder as ml_data_builder
from skill_test.circular_tracker import HARD_POOL_SIZE, get_hard_questions, get_user_test_count
from tests.conftest import InMemoryDatabase

REPO_ROOT = Path(__file__).resolve().parents[2]
ML_SERVICES_DIR = REPO_ROOT / "ml-services"
VALID_LONG_DESC = (
    "Detailed algorithmic challenge description exceeding the minimum 100 character threshold "
    "for circular tracker validation and selection."
)


class TestChallenger2Empirical(unittest.TestCase):
    """Adversarial stress-tests by challenger_2."""

    def setUp(self):
        self.db = InMemoryDatabase("resulistic_db")

    def test_01_memory_bounded_streaming_csv_chunks(self):
        row_counts = [1000, 5000, 20000]
        chunk_size = 50
        peak_memories = {}

        for n_rows in row_counts:
            with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp:
                writer = csv.writer(tmp)
                writer.writerow(["skill", "difficulty", "title", "description", "reference_solution", "tags", "explanation"])
                for i in range(n_rows):
                    diff = "hard" if i % 2 == 0 else "moderate"
                    writer.writerow([
                        "Python", diff,
                        f"Coding Challenge Problem #{i} with long descriptive context",
                        f"Given an array of {i * 10} elements, find the maximum contiguous subarray sum. " * 3,
                        f"def solve_{i}(arr):\n    return max(arr) if arr else 0",
                        "algorithms;dynamic_programming;arrays",
                        "Dynamic programming running state optimization",
                    ])
                tmp_path = tmp.name

            try:
                tracemalloc.start()
                tracemalloc.reset_peak()

                rows_read = 0
                for chunk in data_builder.read_csv_chunks(tmp_path, chunk_size=chunk_size):
                    rows_read += len(chunk)
                    self.assertLessEqual(len(chunk), chunk_size)

                _, peak_mem = tracemalloc.get_traced_memory()
                tracemalloc.stop()

                self.assertEqual(rows_read, n_rows)
                peak_memories[n_rows] = peak_mem
                self.assertLess(peak_mem, 2 * 1024 * 1024)
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)

        ratio = peak_memories[20000] / peak_memories[1000]
        self.assertLess(ratio, 2.5)

    def test_02_memory_streaming_vs_naive_full_read(self):
        n_rows = 10000
        chunk_size = 50

        with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp:
            writer = csv.writer(tmp)
            writer.writerow(["skill", "difficulty", "title", "description", "reference_solution", "tags", "explanation"])
            for i in range(n_rows):
                writer.writerow([
                    "Python", "hard", f"Algorithmic Task #{i}",
                    "Complex string pattern matching with finite automata. " * 5,
                    "def match(s, p): pass", "strings;dp", "KMP pattern search",
                ])
            tmp_path = tmp.name

        try:
            tracemalloc.start()
            tracemalloc.reset_peak()
            with open(tmp_path, "r", encoding="utf-8-sig") as f:
                all_rows = list(csv.DictReader(f))
            naive_len = len(all_rows)
            _, naive_peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            del all_rows

            tracemalloc.start()
            tracemalloc.reset_peak()
            stream_len = 0
            for chunk in data_builder.read_csv_chunks(tmp_path, chunk_size=chunk_size):
                stream_len += len(chunk)
            _, chunk_peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            self.assertEqual(naive_len, n_rows)
            self.assertEqual(stream_len, n_rows)
            savings_factor = naive_peak / max(chunk_peak, 1)
            self.assertGreater(savings_factor, 5.0)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_03_run_pipeline_large_stream_memory_and_counters(self):
        n_rows = 5000
        with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp:
            writer = csv.writer(tmp)
            writer.writerow(["skill", "difficulty", "title", "description", "reference_solution"])
            skills = ["Python", "JavaScript", "Go", "Rust", "SQL"]
            for i in range(n_rows):
                s = skills[i % len(skills)]
                d = "hard" if (i // len(skills)) % 2 == 0 else "moderate"
                writer.writerow([s, d, f"{s} Problem {i}", f"Description {i}", "def solve(): pass"])
            tmp_path = tmp.name

        try:
            tracemalloc.start()
            tracemalloc.reset_peak()
            totals = data_builder.run_pipeline(csv_path=tmp_path, chunk_size=100, dry_run=True, mock_llm=True)
            _, peak_mem = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            self.assertEqual(totals["read"], n_rows)
            self.assertEqual(totals["moderate"] + totals["hard"], n_rows)
            self.assertEqual(totals["solutions"], n_rows)
            self.assertLess(peak_mem, 4 * 1024 * 1024)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_04_circular_tracker_sequential_indices_gapless(self):
        with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp:
            writer = csv.writer(tmp)
            writer.writerow(["skill", "difficulty", "title", "description", "reference_solution", "tags", "explanation"])
            for i in range(60):
                writer.writerow(["Python", "hard", f"Hard Task {i}", f"Desc {i}", f"solve_{i}()", "hard;test", "exp"])
                writer.writerow(["Python", "moderate", f"Mod Task {i}", f"Desc {i}", f"solve_{i}()", "mod;test", "exp"])
            tmp_path = tmp.name

        try:
            totals = data_builder.run_pipeline(csv_path=tmp_path, chunk_size=20, mock_llm=True, db=self.db, clear=True)
            self.assertEqual(totals["hard"], 60)
            self.assertEqual(totals["moderate"], 60)

            hard_docs = list(self.db.questions_hard.find({"skill": "Python"}))
            self.assertEqual(len(hard_docs), 60)
            indices = [doc["index"] for doc in hard_docs]
            self.assertEqual(sorted(indices), list(range(60)))
            self.assertEqual(len(indices), len(set(indices)))
            self.assertTrue(set(range(HARD_POOL_SIZE)).issubset(set(indices)))
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_05_circular_tracker_multi_user_wraparound_stress(self):
        skills = ["Python", "Go"]
        hard_docs = []
        for s in skills:
            for i in range(HARD_POOL_SIZE):
                doc = CodingQuestionDoc(
                    skill=s,
                    index=i,
                    title=f"{s} Hard Question #{i}",
                    description=f"{VALID_LONG_DESC} ({s} #{i})",
                    source="gemini_mutated",
                    tags=["stress_test"],
                ).model_dump()
                hard_docs.append(doc)
        self.db.questions_hard.insert_many(hard_docs)

        n_users = 50
        n_iterations = 100
        count_per_test = 2

        for u_idx in range(n_users):
            user_id = f"user_{u_idx:03d}"
            for _it in range(n_iterations):
                for skill in skills:
                    questions = get_hard_questions(self.db, user_id=user_id, skill=skill, count=count_per_test)
                    self.assertEqual(len(questions), count_per_test)
                    for q in questions:
                        validated = CodingQuestionDoc.model_validate(q)
                        self.assertEqual(validated.skill, skill)
                        self.assertGreaterEqual(validated.index, 0)
                        self.assertLess(validated.index, HARD_POOL_SIZE)
                    idx_0 = questions[0]["index"]
                    idx_1 = questions[1]["index"]
                    self.assertEqual(idx_1, (idx_0 + 1) % HARD_POOL_SIZE)

            for skill in skills:
                self.assertEqual(get_user_test_count(self.db, user_id, skill), n_iterations)

    def test_06_circular_tracker_boundary_wraparound_exact_indices(self):
        skill = "Rust"
        for i in range(HARD_POOL_SIZE):
            self.db.questions_hard.insert_one(
                CodingQuestionDoc(
                    skill=skill, index=i, title=f"Task {i}", description=f"{VALID_LONG_DESC} (#{i})"
                ).model_dump()
            )

        user_id = "boundary_user"
        self.db.user_test_state.insert_one({
            "_id": {"user_id": user_id, "skill": skill},
            "hard_pointer": 47,
            "test_count": 1,
            "last_test_at": "2026-10-05T00:00:00Z",
        })

        questions = get_hard_questions(self.db, user_id=user_id, skill=skill, count=2)
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0]["index"], 49)
        self.assertEqual(questions[1]["index"], 0)

        questions_next = get_hard_questions(self.db, user_id=user_id, skill=skill, count=2)
        self.assertEqual(len(questions_next), 2)
        self.assertEqual(questions_next[0]["index"], 1)
        self.assertEqual(questions_next[1]["index"], 2)

    def test_07_underpopulated_pool_edge_case(self):
        """With pool_size = total_hard, circular_tracker serves 2 valid questions even when total_hard < HARD_POOL_SIZE."""
        skill = "TypeScript"
        for i in range(10):
            self.db.questions_hard.insert_one(
                CodingQuestionDoc(
                    skill=skill, index=i, title=f"TS {i}", description=f"{VALID_LONG_DESC} (TS {i})"
                ).model_dump()
            )

        for trial in range(25):
            questions = get_hard_questions(self.db, user_id=f"under_user_{trial}", skill=skill, count=2)
            self.assertEqual(len(questions), 2)
            self.assertEqual(questions[1]["index"], (questions[0]["index"] + 1) % 10)

    def test_08_backward_compatibility_symbols_and_reexports(self):
        required_symbols = [
            "MutatedQuestion", "get_db", "read_csv_chunks", "mock_mutate",
            "mutate_question", "bulk_insert_documents", "run_pipeline", "seed_mock_data", "main",
        ]
        for symbol in required_symbols:
            self.assertTrue(hasattr(ml_data_builder, symbol))
            self.assertIs(getattr(ml_data_builder, symbol), getattr(data_builder, symbol))

    def test_09_seed_mock_data_execution_and_schema_conformance(self):
        test_skills = ["Python", "FastAPI"]
        with patch("data_builder.get_db", return_value=self.db):
            ml_data_builder.seed_mock_data(test_skills)

        for s in test_skills:
            mod_docs = list(self.db.questions_moderate.find({"skill": s}))
            self.assertEqual(len(mod_docs), 100)
            for d in mod_docs:
                CodingQuestionDoc.model_validate(d)

            hard_docs = list(self.db.questions_hard.find({"skill": s}))
            self.assertEqual(len(hard_docs), 50)
            self.assertEqual(sorted(d["index"] for d in hard_docs), list(range(50)))
            for d in hard_docs:
                CodingQuestionDoc.model_validate(d)

            sol_docs = list(self.db.solutions.find({"skill": s}))
            self.assertEqual(len(sol_docs), 150)
            for d in sol_docs:
                SolutionDoc.model_validate(d)

    def test_10_cli_execution_from_ml_services_module(self):
        script_path = str(ML_SERVICES_DIR / "skill_test" / "data_builder.py")
        res_help = subprocess.run([sys.executable, script_path, "--help"], capture_output=True, text=True, cwd=str(REPO_ROOT))
        self.assertEqual(res_help.returncode, 0, res_help.stderr)
        self.assertIn("--csv", res_help.stdout)
        self.assertIn("--chunk-size", res_help.stdout)

        dummy_content = "skill,difficulty,title,description,reference_solution\nPython,hard,Test Q,Test D,def solve(): pass\n"
        with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp:
            tmp.write(dummy_content)
            tmp_path = tmp.name

        try:
            res_run = subprocess.run(
                [sys.executable, script_path, "--csv", tmp_path, "--mock-llm", "--dry-run"],
                capture_output=True, text=True, cwd=str(REPO_ROOT),
            )
            self.assertEqual(res_run.returncode, 0, res_run.stderr)
            self.assertIn("[data_builder] Complete", res_run.stdout)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_11_incremental_loading_without_clear_preserves_monotonic_indices(self):
        dummy_batch_1 = (
            "skill,difficulty,title,description,reference_solution\n"
            "Go,hard,Batch 1 Problem A,Desc,pass\n"
            "Go,hard,Batch 1 Problem B,Desc,pass\n"
        )
        dummy_batch_2 = (
            "skill,difficulty,title,description,reference_solution\n"
            "Go,hard,Batch 2 Problem C,Desc,pass\n"
            "Go,hard,Batch 2 Problem D,Desc,pass\n"
        )

        with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp1:
            tmp1.write(dummy_batch_1)
            tmp1_path = tmp1.name

        with tempfile.NamedTemporaryFile("w+", encoding="utf-8-sig", delete=False, suffix=".csv") as tmp2:
            tmp2.write(dummy_batch_2)
            tmp2_path = tmp2.name

        try:
            totals_1 = data_builder.run_pipeline(csv_path=tmp1_path, db=self.db, clear=True, mock_llm=True)
            self.assertEqual(totals_1["hard"], 2)
            self.assertEqual([d["index"] for d in self.db.questions_hard.find({"skill": "Go"})], [0, 1])

            totals_2 = data_builder.run_pipeline(csv_path=tmp2_path, db=self.db, clear=False, mock_llm=True)
            self.assertEqual(totals_2["hard"], 2)
            all_indices = [d["index"] for d in self.db.questions_hard.find({"skill": "Go"})]
            self.assertEqual(all_indices, [0, 1, 2, 3])
        finally:
            for p in (tmp1_path, tmp2_path):
                if os.path.exists(p):
                    os.remove(p)
