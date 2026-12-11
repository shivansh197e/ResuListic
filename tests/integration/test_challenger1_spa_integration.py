"""Empirical Adversarial Verification Suite for SPA Integration (Challenger 1)."""

import re
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import main
from tests.conftest import authenticate_test_client

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def extract_button_tags(content: str):
    """Parses HTML to extract every opening <button ...> tag."""
    buttons = []
    i = 0
    n = len(content)
    while i < n:
        if content[i:i + 7].lower() == "<button" and (i + 7 == n or content[i + 7] in " \t\r\n>"):
            start = i
            i += 7
            in_quote = None
            brace_depth = 0
            while i < n:
                ch = content[i]
                if in_quote:
                    if ch == in_quote and (i == 0 or content[i - 1] != "\\"):
                        in_quote = None
                elif ch in ('"', "'", "`"):
                    in_quote = ch
                elif ch == "{":
                    brace_depth += 1
                elif ch == "}":
                    brace_depth = max(0, brace_depth - 1)
                elif ch == ">" and brace_depth == 0 and in_quote is None:
                    buttons.append((start, i + 1, content[start:i + 1]))
                    break
                i += 1
        else:
            i += 1
    return buttons


class TestChallenger1MasterSPAIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api_client, cls.uid, cls.csrf = authenticate_test_client("challenger1_spa@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}

    def test_r1_root_route_serves_html_with_te_vanilla_spa(self):
        resp = self.api_client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers.get("content-type", ""))
        body = resp.text
        low = body.lower()

        self.assertIn('id="root"', body)
        for tok in ("#ECEAE4", "#18181B", "#FF4D00"):
            self.assertIn(tok, body)
        for banned in ("@babel/standalone", "react-dom", "react.production", "cdn.tailwindcss.com", "rounded-full"):
            self.assertNotIn(banned, low)
        self.assertLess(len(body.splitlines()), 1600)
        self.assertLess(len(body.encode("utf-8")), 85000)

    def test_r2_static_index_html_route_serves_identical_bundle(self):
        resp = self.api_client.get("/static/index.html")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers.get("content-type", ""))
        body = resp.text
        low = body.lower()
        self.assertIn('id="root"', body)
        for tok in ("#ECEAE4", "#18181B", "#FF4D00"):
            self.assertIn(tok, body)
        for banned in ("@babel/standalone", "react-dom", "cdn.tailwindcss.com", "rounded-full"):
            self.assertNotIn(banned, low)

    def test_adv_empty_and_whitespace_code_submissions(self):
        for p in ("", "   ", "\t\t\n\r  \n"):
            resp = self.api_client.post(
                "/api/evaluate",
                json={"question_id": "demo_mod_1", "code": p, "mock": True},
                headers=self.headers,
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertFalse(data["passed"])
            self.assertEqual(data["score"], 0)

        resp_comment = self.api_client.post(
            "/api/evaluate",
            json={"question_id": "demo_mod_1", "code": "# only comments\n   ", "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp_comment.status_code, 200)
        c_data = resp_comment.json()
        self.assertFalse(c_data["passed"])
        self.assertLessEqual(c_data["score"], 35)

    def test_adv_syntax_error_defensive_grading(self):
        bad_snippets = [
            "def broken_syntax(:\n    return 42",
            "for x in range(10\n    print(x)",
            "class NonTerminated:\n    def __init__(self):\n        pass???",
            "import @#$ invalid",
        ]
        for snippet in bad_snippets:
            resp = self.api_client.post(
                "/api/evaluate",
                json={"question_id": "demo_mod_1", "code": snippet, "mock": True},
                headers=self.headers,
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertFalse(data["passed"])
            self.assertLessEqual(data["score"], 30)
            self.assertIn("syntax", data["feedback"].lower())

    def test_adv_salary_boundary_clamping_range_0_to_30_lpa(self):
        extreme_cases = [
            {"skills": [], "mcq_score": 0.0, "coding_score": 0.0, "experience_tier": "fresher"},
            {"skills": [], "mcq_score": -999.0, "coding_score": -500.0, "experience_tier": "fresher"},
            {"skills": ["Python", "AWS", "Kubernetes", "System Design"], "mcq_score": 1000.0, "coding_score": 5000.0, "experience_tier": "mid_level"},
            {
                "skills": ["Python", "Go", "Java", "C++", "Rust", "Docker", "Kubernetes", "AWS", "GCP", "Microservices", "Kafka", "PostgreSQL", "Redis"],
                "domain": "Cloud & DevOps",
                "mcq_score": 100.0,
                "coding_score": 100.0,
                "experience_tier": "mid_level",
            },
        ]

        for case in extreme_cases:
            resp = self.api_client.post("/api/predict-salary", json=case, headers=self.headers)
            self.assertEqual(resp.status_code, 200, f"Predict salary failed for {case}: {resp.text}")
            lpa = resp.json().get("predicted_lpa")
            self.assertIsNotNone(lpa)
            self.assertGreaterEqual(lpa, 0.0)
            self.assertLessEqual(lpa, 30.0)

    def test_adv_timer_expiration_and_anti_tampering(self):
        sid = f"c1_exp_{uuid.uuid4().hex[:6]}"
        now_utc = datetime.now(timezone.utc)
        main.db.test_sessions.insert_one({
            "session_id": sid,
            "user_id": self.uid,
            "time_limit_minutes": 120,
            "started_at": (now_utc - timedelta(minutes=130)).isoformat(),
            "expires_at": (now_utc - timedelta(minutes=10)).isoformat(),
            "frontend_payload": {"session_id": sid, "questions": []},
            "evaluation_key": {"0": {"correct_answer": "C"}},
        })

        resp = self.api_client.post(
            "/api/submit-test",
            json={"session_id": sid, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "C"}]},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data.get("status"), "submitted_expired")
        self.assertTrue(data.get("is_expired"))

        resp2 = self.api_client.post(
            "/api/submit-test",
            json={"session_id": sid, "user_id": self.uid, "answers": [{"q_index": 0, "user_answer": "A"}]},
            headers=self.headers,
        )
        self.assertEqual(resp2.status_code, 409)

    def test_inv4_zero_rounded_full_on_all_buttons(self):
        st_content = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        st_btns = extract_button_tags(st_content)
        self.assertGreater(len(st_btns), 0)
        st_violations = [tag for _sp, _ep, tag in st_btns if "rounded-full" in tag]
        self.assertEqual(len(st_violations), 0)

    def test_inv5_mandatory_throw_on_missing_skill_breakdown(self):
        content = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("results?.skill_breakdown?.map", content)
        throw_regex = re.compile(
            r"if\s*\(\s*results\s*&&\s*!results\.skill_breakdown\s*\)\s*\{?\s*throw\s+new\s+Error\s*\(",
            re.DOTALL,
        )
        self.assertTrue(bool(throw_regex.search(content)))

    def test_inv7_zero_build_spa_contract(self):
        content = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        low = content.lower()
        self.assertIn('id="root"', content)
        for tok in ("#ECEAE4", "#18181B", "#FF4D00"):
            self.assertIn(tok, content)
        for banned in ("@babel/standalone", "text/babel", "reactdom.createroot", "react-dom", "cdn.tailwindcss.com", "rounded-full", "linear-gradient"):
            self.assertNotIn(banned, low)
        self.assertNotIn("score_percentage: 94", content)
        self.assertLess(len(content.splitlines()), 1600)
        self.assertLess(len(content.encode("utf-8")), 85000)
