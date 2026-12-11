"""Master Pipeline Verification Suite (Playwright E2E & Streaming PDF/Cleaner Checks)."""

import asyncio
import csv
import os
import shutil
import sys
from pathlib import Path

import pytest

from clean_datasets import clean_all_datasets
from pdf_extractor import test_mock_pdf_extraction_and_retry, test_streaming_memory_footprint
from scraper import test_live_scraping

ROOT = Path(__file__).resolve().parents[2]
EXPECTED_COLUMNS = ["title", "description", "solution", "skill", "difficulty"]
TARGET_FOLDERS = [
    "Data Structure Questions",
    "Datascience questions",
    "mix skill questions",
    "OOPS questions",
    "System design Question",
]


@pytest.mark.requires_playwright
def test_pipeline_end_to_end(tmp_path: Path):
    if os.getenv("RUN_LIVE_TESTS") != "1":
        pytest.skip("Set RUN_LIVE_TESTS=1 to run live Playwright E2E pipeline verification.")

    datasets_dir = ROOT / "datasets"
    for folder in TARGET_FOLDERS:
        shutil.copytree(datasets_dir / folder, tmp_path / folder, ignore=shutil.ignore_patterns("*.pdf"))

    clean_all_datasets(str(tmp_path))
    test_mock_pdf_extraction_and_retry()

    pdf_path = datasets_dir / "Datascience questions" / "1632827939589.pdf"
    if pdf_path.exists():
        test_streaming_memory_footprint(str(pdf_path), max_peak_mb=12.0)

    sys_design_csv = tmp_path / "System design Question" / "cleaned_dataset.csv"
    scraped = asyncio.run(test_live_scraping(target_csv=str(sys_design_csv), min_questions=5))
    assert len(scraped) >= 5

    csv.field_size_limit(min(sys.maxsize, 2147483647))
    for folder in TARGET_FOLDERS:
        csv_path = tmp_path / folder / "cleaned_dataset.csv"
        assert csv_path.exists() and csv_path.stat().st_size > 0
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            assert reader.fieldnames == EXPECTED_COLUMNS
            rows = list(reader)
        assert len(rows) >= 1
        for row in rows:
            assert row["title"] and row["title"].strip().lower() not in ("nan", "null", "none")
            assert row["solution"] and row["solution"].strip().lower() not in ("nan", "null", "none")
            assert row["skill"] and not row["skill"].strip().startswith("[")
            assert row["difficulty"] and row["difficulty"].strip()
