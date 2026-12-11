"""Adversarial Stress Testing Harness for Code Evaluator."""

import json
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed

import main
from skill_test.code_evaluator import evaluate_code, mock_evaluate_code
from tests.conftest import authenticate_test_client


class MockMessage:
    def __init__(self, content: str):
        self.content = content


class MockChoice:
    def __init__(self, content: str):
        self.message = MockMessage(content)


class MockCompletionResponse:
    def __init__(self, content: str):
        self.choices = [MockChoice(content)]


class ConcurrentMockGroqRateLimitClient:
    def __init__(self, fail_count_per_thread: int = 1, success_payload: dict = None):
        self.fail_count = fail_count_per_thread
        self.success_payload = success_payload or {
            "passed": True,
            "score": 92,
            "feedback": "Adversarial test passed successfully.",
            "time_complexity": "O(N log N)",
        }
        self.lock = threading.Lock()
        self.thread_call_counts = {}
        self.total_calls = 0
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        thread_id = threading.get_ident()
        with self.lock:
            self.total_calls += 1
            current = self.thread_call_counts.get(thread_id, 0) + 1
            self.thread_call_counts[thread_id] = current
        if current <= self.fail_count:
            err = Exception("Rate limit reached (429): Concurrent TPM quota exceeded")
            err.status_code = 429
            raise err
        return MockCompletionResponse(json.dumps(self.success_payload))


class AdversarialEvaluatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client, cls.uid, cls.csrf = authenticate_test_client("adv_eval@example.com")
        cls.headers = {"X-CSRF-Token": cls.csrf}

    def test_v1_1_massive_code_string_100kb(self):
        func_template = "def helper_{i}(x):\n    return x + {i}\n"
        massive_code = "\n".join(func_template.format(i=i) for i in range(2500))
        massive_code += "\ndef solve(x):\n    return sum(helper_0(x) for _ in range(10))\n"
        t0 = time.perf_counter()
        res = mock_evaluate_code(massive_code, "Massive problem", "def solve(x): return x")
        self.assertLess(time.perf_counter() - t0, 1.0)
        self.assertEqual(set(res.keys()), {"passed", "score", "feedback", "time_complexity"})
        self.assertTrue(res["passed"])

    def test_v1_2_massive_code_string_via_fastapi(self):
        large_comment = "# " + ("A" * 80) + "\n"
        code = large_comment * 1500 + "def solve(x):\n    return x * 2\n"
        resp = self.client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": "demo_mod_1", "code": code, "mock": True},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["passed"])

    def test_v1_3_non_ascii_unicode_emojis_multibyte(self):
        unicode_code = (
            "# Тестирование юникода и эмодзи 🚀💻🔥\n"
            "def 解决问题(数据: list, 因子: int = 42) -> dict:\n"
            "    resultado = {'статус': 'успех', 'emoji': '🚀'}\n"
            "    return resultado\n"
        )
        res = mock_evaluate_code(unicode_code, "Unicode description 🌐", "def 解决问题(): pass")
        self.assertTrue(res["passed"])

    def test_v1_4_escaped_quotes_and_nested_strings(self):
        escaped_code = (
            'import re\n'
            'def solve(text: str) -> str:\n'
            '    pattern = r"^\\"\'[a-zA-Z0-9_\\\\-\\\\.]+\'\\"$"\n'
            '    return re.sub(pattern, "\\\\1", text)\n'
        )
        res = mock_evaluate_code(escaped_code, "Escaped quotes problem", "def solve(): pass")
        self.assertTrue(res["passed"])

    def test_v1_8_static_analysis_safety_malicious_code(self):
        for snippet in ("import os\nos.system('echo dangerous')", "import sys\nsys.exit(1)", "while True:\n    pass", "raise RuntimeError('Boom')"):
            t0 = time.perf_counter()
            res = mock_evaluate_code(snippet, "Safety check", "safe()")
            self.assertLess(time.perf_counter() - t0, 0.05)
            self.assertEqual(set(res.keys()), {"passed", "score", "feedback", "time_complexity"})

    def test_v1_9_null_byte_resilience_in_fastapi(self):
        resp = self.client.post(
            "/api/evaluate",
            json={"user_id": self.uid, "question_id": "demo_mod_1", "code": "def solve():\x00 return 42", "mock": True},
            headers=self.headers,
        )
        self.assertIn(resp.status_code, (200, 422))

    def test_v2_1_rapid_concurrent_requests_20_threads(self):
        def make_request(idx: int):
            resp = self.client.post(
                "/api/evaluate",
                json={"user_id": self.uid, "question_id": "demo_mod_1", "code": f"def solve_{idx}(x):\n    return x + {idx}", "mock": True},
                headers=self.headers,
            )
            return resp.status_code, resp.json()

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = [f.result() for f in as_completed([executor.submit(make_request, i) for i in range(20)])]

        self.assertEqual(len(results), 20)
        for status_code, data in results:
            self.assertEqual(status_code, 200)
            self.assertTrue(data["passed"])

    def test_v2_2_concurrent_rate_limiting_exponential_backoff(self):
        num_threads = 5
        shared_mock_client = ConcurrentMockGroqRateLimitClient(fail_count_per_thread=1)

        def evaluate_worker(idx: int):
            t0 = time.perf_counter()
            res = evaluate_code(
                code=f"def solve_{idx}(): return {idx}",
                problem_description=f"Concurrent backoff problem {idx}",
                reference_solution=f"def solve(): return {idx}",
                client=shared_mock_client,
                mock=False,
                max_retries=3,
            )
            return res, time.perf_counter() - t0

        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            results = [f.result() for f in as_completed([executor.submit(evaluate_worker, i) for i in range(num_threads)])]

        for res, elapsed in results:
            self.assertTrue(res["passed"])
            self.assertEqual(res["score"], 92)
            self.assertGreaterEqual(elapsed, 0.4)
        self.assertEqual(shared_mock_client.total_calls, num_threads * 2)

    def test_v2_3_concurrent_rate_limit_exhaustion_safety(self):
        exhausted_client = ConcurrentMockGroqRateLimitClient(fail_count_per_thread=10)

        def failing_worker(idx: int):
            try:
                evaluate_code(code=f"def solve_{idx}(): pass", problem_description="Exhausted", reference_solution="solve()", client=exhausted_client, mock=False, max_retries=2)
                return False
            except Exception:
                return True

        with ThreadPoolExecutor(max_workers=4) as executor:
            caught = [f.result() for f in as_completed([executor.submit(failing_worker, i) for i in range(4)])]
        self.assertTrue(all(caught))

    def test_v3_2_llm_json_score_clamping_and_extra_key_stripping(self):
        class MockLLMVarianceClient:
            def __init__(self, response_dict: dict):
                self.response_dict = response_dict
                self.chat = self
                self.completions = self

            def create(self, **kwargs):
                return MockCompletionResponse(json.dumps(self.response_dict))

        res_high = evaluate_code("code", "desc", "sol", client=MockLLMVarianceClient({"passed": True, "score": 150, "feedback": "Great", "time_complexity": "O(1)"}), mock=False)
        self.assertEqual(res_high["score"], 100)

        res_low = evaluate_code("code", "desc", "sol", client=MockLLMVarianceClient({"passed": False, "score": -25, "feedback": "Poor", "time_complexity": "O(N)"}), mock=False)
        self.assertEqual(res_low["score"], 0)

        res_extra = evaluate_code("code", "desc", "sol", client=MockLLMVarianceClient({"passed": True, "score": 85, "feedback": "Valid", "time_complexity": "O(N)", "hallucinated": 1}), mock=False)
        self.assertEqual(set(res_extra.keys()), {"passed", "score", "feedback", "time_complexity"})

    def test_v3_3_fastapi_zero_500_guarantee_adversarial_payloads(self):
        adversarial_payloads = [
            {},
            {"user_id": 123},
            {"user_id": self.uid, "question_id": "demo_mod_1", "code": "", "mock": True},
            {"user_id": self.uid, "question_id": "non_existent_12345", "code": "def solve(): pass", "mock": True},
            {"user_id": self.uid, "question_id": "demo_mod_1", "code": "def broken(:", "mock": True},
        ]
        for payload in adversarial_payloads:
            resp = self.client.post("/api/evaluate", json=payload, headers=self.headers)
            self.assertNotEqual(resp.status_code, 500)
            self.assertIn(resp.status_code, (200, 404, 422))
        self.assertIsNotNone(main.app)
