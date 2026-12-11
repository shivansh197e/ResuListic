"""Automated Verification Suite for Time-Bound Test Sessions (120m aligned, real OTP auth)."""

import os
import subprocess
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

import main
from schema.question_schema import TestSessionOut
from skill_test.question_selector import generate_test_session
from tests.conftest import authenticate_test_client

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TestTimeBoundSessionContract(unittest.TestCase):
    """R1: Test Session Contract and Expiration Arithmetic (120m)."""

    def test_schema_contract_defaults_and_fields(self):
        fields = TestSessionOut.model_fields
        self.assertIn("time_limit_minutes", fields)
        self.assertIn("started_at", fields)
        self.assertIn("expires_at", fields)

        started = datetime.now(timezone.utc).isoformat()
        expires = (datetime.now(timezone.utc) + timedelta(minutes=120)).isoformat()
        session = TestSessionOut(
            session_id="test_sess_001",
            user_id="user_123",
            skills_tested=["Python"],
            total_questions=25,
            questions=[],
            created_at=started,
            time_limit_minutes=120,
            started_at=started,
            expires_at=expires,
        )
        self.assertEqual(session.time_limit_minutes, 120)
        self.assertEqual(session.started_at, started)
        self.assertEqual(session.expires_at, expires)

    @patch("skill_test.question_selector.generate_mcq_questions")
    def test_generate_session_120_minute_contract(self, mock_mcq):
        mock_mcq.return_value = [
            {
                "public_data": {"question_id": f"q_{i}", "skill": "DSA", "difficulty": "easy", "source": "ai", "question_type": "mcq", "question": f"Q{i}", "options": ["A", "B", "C", "D"]},
                "evaluation_data": {"correct_answer": "A", "explanation": "test"},
            }
            for i in range(20)
        ]
        session = generate_test_session(main.db, user_id="test_time_user", selected_skills=["DSA"], time_limit_minutes=120)
        self.assertEqual(session.get("time_limit_minutes"), 120)
        started_dt = datetime.fromisoformat(session["started_at"].replace("Z", "+00:00"))
        expires_dt = datetime.fromisoformat(session["expires_at"].replace("Z", "+00:00"))
        self.assertEqual(expires_dt - started_dt, timedelta(minutes=120))

    @patch("skill_test.question_selector.generate_mcq_questions")
    def test_generate_session_custom_limit(self, mock_mcq):
        mock_mcq.return_value = [
            {
                "public_data": {"question_id": f"q_{i}", "skill": "Python", "difficulty": "easy", "source": "ai", "question_type": "mcq", "question": f"Q{i}", "options": ["A", "B", "C", "D"]},
                "evaluation_data": {"correct_answer": "A", "explanation": "test"},
            }
            for i in range(20)
        ]
        session = generate_test_session(main.db, user_id="custom_user", selected_skills=["Python"], time_limit_minutes=45)
        self.assertEqual(session.get("time_limit_minutes"), 45)
        started_dt = datetime.fromisoformat(session["started_at"].replace("Z", "+00:00"))
        expires_dt = datetime.fromisoformat(session["expires_at"].replace("Z", "+00:00"))
        self.assertEqual(expires_dt - started_dt, timedelta(minutes=45))


class TestApiSubmissionEnforcement(unittest.TestCase):
    """R3: API Submission Enforcement (POST /api/submit-test, 120m deadline)."""

    @classmethod
    def setUpClass(cls):
        cls.client, cls.uid, cls.csrf = authenticate_test_client("time_bound@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}

    def _create_mock_session(self, session_id: str, minutes_offset_start: int, minutes_limit: int = 120) -> dict:
        now_utc = datetime.now(timezone.utc)
        started_dt = now_utc + timedelta(minutes=minutes_offset_start)
        expires_dt = started_dt + timedelta(minutes=minutes_limit)
        started_at = started_dt.isoformat()
        expires_at = expires_dt.isoformat()

        session_doc = {
            "session_id": session_id,
            "user_id": self.uid,
            "time_limit_minutes": minutes_limit,
            "started_at": started_at,
            "expires_at": expires_at,
            "frontend_payload": {
                "session_id": session_id,
                "user_id": self.uid,
                "skills_tested": ["DSA"],
                "total_questions": 2,
                "questions": [
                    {"q_index": 0, "question_type": "mcq", "question": "Q1", "options": ["A", "B", "C", "D"]},
                    {"q_index": 1, "question_type": "mcq", "question": "Q2", "options": ["A", "B", "C", "D"]},
                ],
                "created_at": started_at,
                "time_limit_minutes": minutes_limit,
                "started_at": started_at,
                "expires_at": expires_at,
            },
            "evaluation_key": {
                "0": {"question_type": "mcq", "correct_answer": "B", "explanation": "B is correct"},
                "1": {"question_type": "mcq", "correct_answer": "C", "explanation": "C is correct"},
            },
        }
        main.test_sessions_collection.insert_one(session_doc)
        return session_doc

    def test_submission_within_120_minutes_succeeds(self):
        session_id = f"test_valid_{uuid.uuid4().hex[:8]}"
        self._create_mock_session(session_id, minutes_offset_start=-95, minutes_limit=120)
        response = self.client.post(
            "/api/submit-test",
            json={"session_id": session_id, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "B"}, {"q_index": 1, "user_answer": "C"}]},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "submitted")
        self.assertFalse(data["is_expired"])

    def test_submission_past_120_minutes_tagged_submitted_expired(self):
        session_id = f"test_exp_{uuid.uuid4().hex[:8]}"
        self._create_mock_session(session_id, minutes_offset_start=-125, minutes_limit=120)
        response = self.client.post(
            "/api/submit-test",
            json={"session_id": session_id, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "B"}, {"q_index": 1, "user_answer": "A"}]},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "submitted_expired")
        self.assertTrue(data["is_expired"])
        self.assertGreater(data["duration_seconds"], 7200)

    def test_submission_non_existent_session_404(self):
        response = self.client.post(
            "/api/submit-test",
            json={"session_id": "non_existent_sess_99999", "user_id": self.uid, "answers": []},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 404)

    def test_submission_fallback_expired_when_expires_at_corrupted(self):
        session_id = f"test_corrupt_{uuid.uuid4().hex[:8]}"
        started_dt = datetime.now(timezone.utc) - timedelta(minutes=130)
        main.test_sessions_collection.insert_one({
            "session_id": session_id,
            "user_id": self.uid,
            "time_limit_minutes": 120,
            "started_at": started_dt.isoformat(),
            "expires_at": "CORRUPTED_TIMESTAMP",
            "frontend_payload": {
                "session_id": session_id,
                "user_id": self.uid,
                "skills_tested": ["DSA"],
                "total_questions": 1,
                "questions": [{"q_index": 0, "question_type": "mcq", "question": "Q1"}],
                "created_at": started_dt.isoformat(),
                "time_limit_minutes": 120,
                "started_at": started_dt.isoformat(),
                "expires_at": "CORRUPTED_TIMESTAMP",
            },
            "evaluation_key": {"0": {"question_type": "mcq", "correct_answer": "B"}},
        })
        response = self.client.post(
            "/api/submit-test",
            json={"session_id": session_id, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "B"}]},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "submitted_expired")
        self.assertTrue(response.json()["is_expired"])


@pytest.mark.requires_mongo
class TestCliSimulatorTimerAndAutoSubmit(unittest.TestCase):
    """CLI Simulator Timer & Auto-Submit on Expiration (take_test.py)."""

    @classmethod
    def setUpClass(cls):
        if os.getenv("RUN_LIVE_TESTS") != "1" or not os.getenv("MONGODB_URI"):
            raise unittest.SkipTest("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live CLI tests.")
        cls.python_exe = sys.executable
        cls.take_test_path = str(PROJECT_ROOT / "take_test.py")

    def _run_cli(self, args, input_data=None, timeout=60):
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["FAST_MOCK_MCQ"] = "1"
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

    def test_cli_displays_remaining_time_format(self):
        proc = self._run_cli(["--skill", "DSA", "--user-id", "cli_timer_user"], input_data="A\nB\n", timeout=75)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[Time Remaining:", proc.stdout)

    def test_cli_auto_submits_on_time_limit_expiration(self):
        proc = self._run_cli(
            ["--skill", "DSA", "--user-id", "cli_exp_user", "--time-limit-minutes", "0"],
            input_data="A\nB\n",
            timeout=75,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Auto-submitting completed answers so far...", proc.stdout)
        self.assertIn("TEST COMPLETE!", proc.stdout)
