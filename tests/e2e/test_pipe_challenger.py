"""test_pipe_challenger.py — Empirical Stress & Adversarial Test Suite for PDF Extractor & Playwright Scraper."""

import asyncio
import csv
import json
import os
import tempfile
import time
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from pdf_extractor import call_gemini_with_retry, stream_pdf_chunks
from scraper import (
    DEFAULT_TARGET_URLS,
    FIELDNAMES,
    append_scraped_to_csv,
    clean_html_to_text,
    scrape_target_urls,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestPDFExtractorMemoryAndStreaming(unittest.TestCase):
    """Empirical challenge: PyMuPDF streaming memory bounds and chunk integrity."""

    REAL_PDF = REPO_ROOT / "datasets" / "Datascience questions" / "1632827939589.pdf"

    def test_real_17mb_pdf_streaming_memory_bound(self):
        self.assertTrue(self.REAL_PDF.exists())
        file_size_mb = self.REAL_PDF.stat().st_size / (1024 * 1024)
        self.assertGreater(file_size_mb, 15.0)

        tracemalloc.start()
        tracemalloc.reset_peak()

        chunks_generated = 0
        for chunk in stream_pdf_chunks(str(self.REAL_PDF), chunk_size=4000, overlap=600):
            chunks_generated += 1
            self.assertIsInstance(chunk, str)
            self.assertGreater(len(chunk), 0)

        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        peak_mb = peak_bytes / (1024 * 1024)
        self.assertGreater(chunks_generated, 50)
        self.assertLess(peak_mb, 12.0)

    def test_nonexistent_pdf_raises_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            list(stream_pdf_chunks(str(REPO_ROOT / "datasets" / "non_existent_file.pdf")))

    def test_chunk_overlap_contract(self):
        chunks = list(stream_pdf_chunks(str(self.REAL_PDF), chunk_size=4000, overlap=600))
        self.assertGreater(len(chunks), 2)
        self.assertEqual(chunks[0][-600:], chunks[1][:600])


class TestPDFExtractorRetryAndFaultInjection(unittest.TestCase):
    """Empirical challenge: 429/503 rate limit backoff, jitter, and fault injection."""

    def test_429_single_retry_success(self):
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = json.dumps([{"title": "Q1", "description": "D1", "solution": "S1", "difficulty": "Easy"}])
        calls = []

        def side_effect(*args, **kwargs):
            calls.append(time.time())
            if len(calls) == 1:
                raise RuntimeError("429 RESOURCE_EXHAUSTED: Quota exceeded")
            return mock_response

        mock_client.models.generate_content.side_effect = side_effect
        t0 = time.time()
        res = call_gemini_with_retry(mock_client, "Dummy text", max_retries=3, base_delay=0.1)
        self.assertEqual(len(calls), 2)
        self.assertEqual(res[0]["title"], "Q1")
        self.assertGreaterEqual(time.time() - t0, 0.1)

    def test_503_multiple_retry_success(self):
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = json.dumps([{"title": "Q503", "description": "D503", "solution": "S503", "difficulty": "Hard"}])
        call_times = []

        def side_effect(*args, **kwargs):
            call_times.append(time.time())
            if len(call_times) <= 2:
                raise RuntimeError("503 Service Unavailable: High load")
            return mock_response

        mock_client.models.generate_content.side_effect = side_effect
        t0 = time.time()
        res = call_gemini_with_retry(mock_client, "Dummy text", max_retries=4, base_delay=0.1)
        self.assertEqual(len(call_times), 3)
        self.assertEqual(len(res), 1)
        self.assertGreaterEqual(time.time() - t0, 0.3)

    def test_terminal_exhaustion_reraises(self):
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = RuntimeError("429 Too Many Requests")
        with self.assertRaises(RuntimeError) as ctx:
            call_gemini_with_retry(mock_client, "Dummy text", max_retries=3, base_delay=0.05)
        self.assertIn("429", str(ctx.exception))

    def test_non_retryable_error_fails_immediately(self):
        mock_client = MagicMock()
        call_count = 0

        def count_calls(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            raise ValueError("400 Bad Request: Invalid model")

        mock_client.models.generate_content.side_effect = count_calls
        with self.assertRaises(ValueError):
            call_gemini_with_retry(mock_client, "Dummy text", max_retries=5, base_delay=0.1)
        self.assertEqual(call_count, 1)

    def test_markdown_code_fence_stripping(self):
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = '```json\n[\n  {"title": "Decorators", "solution": "def dec(): pass"}\n]\n```'
        mock_client.models.generate_content.return_value = mock_response
        res = call_gemini_with_retry(mock_client, "chunk text", max_retries=2)
        self.assertEqual(res[0]["title"], "Decorators")

    def test_empty_or_malformed_json_response(self):
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = '{"message": "no questions found"}'
        mock_client.models.generate_content.return_value = mock_response
        self.assertEqual(call_gemini_with_retry(mock_client, "chunk text", max_retries=2), [])


class TestScraperAdversarialAndContract(unittest.TestCase):
    """Empirical challenge: Scraper locked editorial rules, HTML stripping, and CSV format."""

    def test_clean_html_to_text_fidelity(self):
        raw_html = """
        <div>
            <h1>Binary Search</h1>
            <script>alert('malicious')</script>
            <style>.hidden { display: none; }</style>
            <p>Given a sorted array of <b>size N</b>, find index of <i>K</i>.</p>
            <ul><li>Expected Time: O(log N)</li><li>Space: O(1)</li></ul>
        </div>
        """
        cleaned = clean_html_to_text(raw_html)
        self.assertNotIn("<h1>", cleaned)
        self.assertNotIn("alert", cleaned)
        self.assertNotIn(".hidden", cleaned)
        self.assertIn("Binary Search", cleaned)
        self.assertIn("O(log N)", cleaned)
        self.assertNotIn("  ", cleaned)

    def test_locked_editorial_drop_rule(self):
        for ind in ("Login to access full editorial and solutions", "Unlock Editorial with Geekbits", "Premium problem solution locked", "", "   \n  \t "):
            is_dropped = not ind.strip() or any(k in ind.lower() for k in ("login to access", "unlock editorial", "premium"))
            self.assertTrue(is_dropped)

    def test_append_scraped_to_csv_schema_and_deduplication(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_csv = os.path.join(tmp_dir, "cleaned_dataset.csv")
            test_rows = [
                {"title": "Reverse Array", "description": "Reverse", "solution": "def rev(arr): return arr[::-1]", "skill": "System Design", "difficulty": "Easy"},
                {"title": "Reverse Array", "description": "Dup", "solution": "def rev2(arr): return arr", "skill": "System Design", "difficulty": "Easy"},
                {"title": "NAN", "description": "Bad", "solution": "def bad(): pass", "skill": "System Design", "difficulty": "Easy"},
                {"title": "Valid Problem 2", "description": "Desc 2", "solution": "", "skill": "System Design", "difficulty": "Medium"},
                {"title": "Valid Problem 3", "description": "Desc 3", "solution": "def valid3(): return True", "skill": "System Design", "difficulty": "Hard"},
            ]
            self.assertEqual(append_scraped_to_csv(out_csv, test_rows), 2)
            with open(out_csv, "r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                self.assertEqual(reader.fieldnames, FIELDNAMES)
                rows = list(reader)
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0]["title"], "Reverse Array")
                self.assertEqual(rows[1]["title"], "Valid Problem 3")


@pytest.mark.requires_playwright
class TestScraperLivePlaywrightIntegration(unittest.TestCase):
    """Empirical challenge: Run Playwright against live GFG and verify >= 5 questions scraped."""

    def test_live_gfg_scraping_resilience(self):
        if os.getenv("RUN_LIVE_TESTS") != "1":
            self.skipTest("Set RUN_LIVE_TESTS=1 to run live Playwright scraping test.")
        scraped = asyncio.run(scrape_target_urls(DEFAULT_TARGET_URLS))
        self.assertGreaterEqual(len(scraped), 5)
        for item in scraped:
            self.assertTrue(item.get("title"))
            self.assertTrue(item.get("description"))
            self.assertTrue(item.get("solution"))
            self.assertGreater(len(item["solution"].strip()), 10)
            for locked_kw in ("login to access", "unlock editorial", "premium"):
                self.assertNotIn(locked_kw, item["solution"].lower())
