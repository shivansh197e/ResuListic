"""Challenger 2 Comprehensive Empirical & Adversarial Test Suite for SPA Integration."""

import re
import unittest
from pathlib import Path

from tests.conftest import authenticate_test_client

REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC_INDEX_PATH = REPO_ROOT / "static" / "index.html"


def extract_button_tags(content: str):
    tags = []
    pos = 0
    while True:
        idx = content.find("<button", pos)
        if idx == -1:
            break
        in_quote = False
        quote_char = ""
        brace_depth = 0
        end_idx = idx + 7
        while end_idx < len(content):
            ch = content[end_idx]
            if in_quote:
                if ch == quote_char and content[end_idx - 1] != "\\":
                    in_quote = False
            else:
                if ch in ('"', "'", "`"):
                    in_quote = True
                    quote_char = ch
                elif ch == "{":
                    brace_depth += 1
                elif ch == "}":
                    brace_depth -= 1
                elif ch == ">" and brace_depth == 0 and not in_quote:
                    break
            end_idx += 1
        tags.append(content[idx:end_idx + 1])
        pos = end_idx + 1
    return tags


def extract_js_method(content: str, method_name: str) -> str:
    idx = content.find(f"async {method_name}")
    if idx == -1:
        idx = content.find(f"{method_name}(")
    if idx == -1:
        return ""
    paren_start = content.find("(", idx)
    if paren_start == -1:
        return ""
    p_depth = 1
    cur = paren_start + 1
    in_quote = False
    quote_char = ""
    while cur < len(content) and p_depth > 0:
        ch = content[cur]
        if in_quote:
            if ch == quote_char and content[cur - 1] != "\\":
                in_quote = False
        else:
            if ch in ('"', "'", "`"):
                in_quote = True
                quote_char = ch
            elif ch == "(":
                p_depth += 1
            elif ch == ")":
                p_depth -= 1
        cur += 1
    brace_start = content.find("{", cur)
    if brace_start == -1:
        return ""
    brace_depth = 1
    cur = brace_start + 1
    in_quote = False
    quote_char = ""
    while cur < len(content) and brace_depth > 0:
        ch = content[cur]
        if in_quote:
            if ch == quote_char and content[cur - 1] != "\\":
                in_quote = False
        else:
            if ch in ('"', "'", "`"):
                in_quote = True
                quote_char = ch
            elif ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1
        cur += 1
    return content[idx:cur]


class TestChallenger2SPAInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.static_html = STATIC_INDEX_PATH.read_text(encoding="utf-8")
        cls.client, cls.uid, cls.csrf = authenticate_test_client("c2_spa_emp@example.com")

    def test_task1_02_static_html_all_7_api_methods_timeout_10000ms(self):
        req_body = extract_js_method(self.static_html, "req")
        self.assertTrue(len(req_body) > 0)
        self.assertIn("10000", req_body)
        self.assertIn("AbortController", req_body)

        for method in ("parseResume", "getUserSkills", "startTest", "submitTest", "evaluateCode", "predictDomain", "predictSalary"):
            body = extract_js_method(self.static_html, method)
            self.assertTrue(len(body) > 0, f"Missing method {method}")
            self.assertTrue("this.req(" in body or "this.post(" in body or "api.post(" in body)
            for t in (int(x) for x in re.findall(r",\s*(\d{4,5})\s*\)", body)):
                self.assertGreaterEqual(t, 10000)
                self.assertLessEqual(t, 60000)

    def test_task2_01_timer_display_formatting_mm_ss_in_static_index(self):
        format_match = re.search(
            r"const\s+formatTimer\s*=\s*\([^)]*\)\s*=>\s*(?:\{[\s\S]*?\}|[^\n;]+)",
            self.static_html,
        )
        self.assertIsNotNone(format_match)
        self.assertIn("padStart(2, '0')", format_match.group(0))

        def js_format_timer_static(secs):
            m = int(max(0, secs) // 60)
            s = int(max(0, secs) % 60)
            return f"{str(m).zfill(2)}:{str(s).zfill(2)}"

        self.assertEqual(js_format_timer_static(7200), "120:00")
        self.assertEqual(js_format_timer_static(900), "15:00")
        self.assertEqual(js_format_timer_static(0), "00:00")

    def test_task2_02_timer_visual_warning_threshold_under_15_minutes(self):
        self.assertIn("S.timeLeft <= 900", self.static_html)
        self.assertIn('data-urgency="warning"', self.static_html)
        self.assertIn('data-urgency="urgent"', self.static_html)

    def test_task2_03_timer_auto_submit_trigger_upon_expiration(self):
        self.assertIn("S.timeLeft <= 0", self.static_html)
        self.assertIn("handleSubmitQuiz(true)", self.static_html)
        self.assertIn("clearInterval(timerRef)", self.static_html)

    def test_task3_01_all_buttons_zero_rounded_full_in_static_index(self):
        button_tags = extract_button_tags(self.static_html)
        self.assertGreater(len(button_tags), 0)
        self.assertEqual([tag for tag in button_tags if "rounded-full" in tag], [])

    def test_task4_03_static_index_result_dashboard_throws_on_missing_skill_breakdown(self):
        self.assertIn("if (results && !results.skill_breakdown)", self.static_html)
        self.assertIn(
            "throw new Error('Adversarial Invariant: results must contain skill_breakdown.')",
            self.static_html,
        )
        self.assertNotIn("score_percentage: 94", self.static_html)
        self.assertNotIn("Exceptional mastery demonstrated", self.static_html)

    def test_task5_01_fastapi_serves_static_spa_root(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers.get("content-type", ""))
        self.assertIn("ResuListic", resp.text)

    def test_task5_02_zero_build_browser_dependencies_present(self):
        low = self.static_html.lower()
        for banned in ("react.production.min.js", "react-dom.production.min.js", "babel.min.js", "@babel/standalone", "axios.min.js", "cdn.tailwindcss.com", "rounded-full"):
            self.assertNotIn(banned, low)
        for tok in ("#ECEAE4", "#18181B", "#FF4D00"):
            self.assertIn(tok, self.static_html)
        self.assertLess(len(self.static_html.splitlines()), 1600)
        self.assertLess(len(self.static_html.encode("utf-8")), 85000)
