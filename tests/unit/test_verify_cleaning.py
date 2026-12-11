"""Automated verification suite for LeetCode dataset cleaner."""

import csv
import sys
from pathlib import Path

import pytest

from clean_leetcode import FIELDNAMES, clean_leetcode

ROOT = Path(__file__).resolve().parents[2]
INPUT_FILE = ROOT / "datasets" / "leetcode_problems.csv"
OUTPUT_FILE = ROOT / "datasets" / "cleaned_leetcode.csv"
EXPECTED_COLUMNS = ["title", "description", "solution", "skill", "difficulty"]
EXPECTED_ROW_COUNT = 840
FALLBACK_TITLES = {"Count Numbers with Unique Digits", "Max Chunks To Make Sorted"}


@pytest.fixture
def rows() -> list[dict[str, str]]:
    csv.field_size_limit(min(sys.maxsize, 2147483647))
    with open(OUTPUT_FILE, mode="r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader)


def test_cleaner_execution(tmp_path: Path) -> None:
    """Run clean_leetcode against tmp_path so tracked datasets/cleaned_leetcode.csv is never mutated."""
    out_file = tmp_path / "cleaned_leetcode.csv"
    metrics = clean_leetcode(input_path=str(INPUT_FILE), output_path=str(out_file))

    assert metrics["total_read"] == 3549
    assert metrics["total_written"] == EXPECTED_ROW_COUNT
    assert metrics["dropped_no_solution"] == 2709
    assert metrics["defaulted_skill"] == 2
    assert out_file.exists()
    assert out_file.stat().st_size > 0
    assert FIELDNAMES == EXPECTED_COLUMNS


def test_schema_and_columns() -> None:
    """Verify exact 5 columns and RFC-4180 parsing."""
    csv.field_size_limit(min(sys.maxsize, 2147483647))
    with open(OUTPUT_FILE, mode="r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == EXPECTED_COLUMNS
        assert len(reader.fieldnames) == 5
        loaded_rows = list(reader)
    assert len(loaded_rows) == EXPECTED_ROW_COUNT


def test_solution_integrity(rows: list[dict[str, str]]) -> None:
    """Assert zero NaN / null / empty values in solution column."""
    empty_solutions = []
    for idx, r in enumerate(rows, start=1):
        sol = r.get("solution")
        if sol is None or not sol.strip():
            empty_solutions.append((idx, r.get("title")))
    assert not empty_solutions, f"Found {len(empty_solutions)} rows with empty solution: {empty_solutions[:5]}"


def test_skill_formatting(rows: list[dict[str, str]]) -> None:
    """Assert skill column contains clean strings (no stringified list syntax)."""
    invalid_skills = []
    for idx, r in enumerate(rows, start=1):
        skill = r.get("skill")
        if not skill or not skill.strip():
            invalid_skills.append((idx, r.get("title"), "Empty skill"))
        elif skill.strip().startswith("[") or skill.strip().endswith("]"):
            invalid_skills.append((idx, r.get("title"), f"Stringified list: {skill}"))
        elif skill.strip().startswith(("'", '"')):
            invalid_skills.append((idx, r.get("title"), f"Leading quotes: {skill}"))
    assert not invalid_skills, f"Found {len(invalid_skills)} invalid skill values: {invalid_skills[:5]}"

    python_skills = [r for r in rows if r.get("skill") == "Python"]
    assert len(python_skills) == 2
    for r in rows:
        if r.get("title") in FALLBACK_TITLES:
            assert r.get("skill") == "Python"


def test_pandas_compatibility() -> None:
    """Load with pandas (if installed) to confirm zero NaN in solution."""
    try:
        import pandas as pd
    except ImportError:
        pytest.skip("pandas not installed")

    df = pd.read_csv(OUTPUT_FILE, keep_default_na=False)
    assert list(df.columns) == EXPECTED_COLUMNS
    assert len(df) == EXPECTED_ROW_COUNT
    assert (df["solution"] == "").sum() == 0
    assert not df["skill"].str.startswith("[").any()
    assert not df["skill"].str.endswith("]").any()
