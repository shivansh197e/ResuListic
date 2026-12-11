"""Independent Adversarial Stress Test Suite for Heterogeneous Cleaner and Schema Invariants."""

import csv
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Dict

from clean_datasets import (
    FIELDNAMES,
    FOLDER_SKILL_MAP,
    clean_all_datasets,
    clean_directory,
    clean_markdown_text,
    is_valid_text,
    parse_csv_file,
    parse_ipynb_file,
)

ROOT = Path(__file__).resolve().parents[2]
DATASETS_DIR = ROOT / "datasets"

TARGET_FOLDERS = [
    "Data Structure Questions",
    "Datascience questions",
    "mix skill questions",
    "OOPS questions",
    "System design Question",
]


def test_schema_invariants_across_all_5_directories() -> None:
    """Mathematical schema invariant assertion on existing 5 cleaned_dataset.csv files."""
    csv.field_size_limit(min(sys.maxsize, 2147483647))

    summary: Dict[str, int] = {}
    for folder in TARGET_FOLDERS:
        path = DATASETS_DIR / folder / "cleaned_dataset.csv"
        assert path.exists(), f"FAIL: {path} does not exist!"
        assert path.stat().st_size > 0, f"FAIL: {path} is 0 bytes!"

        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            assert header == FIELDNAMES, f"FAIL in {folder}: Header {header} != {FIELDNAMES}"

            row_count = 0
            for line_idx, row in enumerate(reader, start=2):
                row_count += 1
                assert len(row) == 5, (
                    f"FAIL in {folder} line {line_idx}: expected 5 columns, got {len(row)}: {row}"
                )

                title, _desc, sol, skill, diff = row
                assert title is not None
                t_str = title.strip()
                assert len(t_str) > 0
                assert t_str.lower() not in ("nan", "null", "none", "n/a", "[]")

                assert sol is not None
                s_str = sol.strip()
                assert len(s_str) > 0
                assert s_str.lower() not in ("nan", "null", "none", "n/a", "[]")

                expected_skill = FOLDER_SKILL_MAP[folder]
                assert skill == expected_skill
                assert len(diff.strip()) > 0

            assert row_count > 0, f"FAIL: {folder} has 0 rows!"
            summary[folder] = row_count

    try:
        import pandas as pd

        for folder in TARGET_FOLDERS:
            path = DATASETS_DIR / folder / "cleaned_dataset.csv"
            df = pd.read_csv(path, keep_default_na=False)
            assert list(df.columns) == FIELDNAMES
            assert df.isna().sum().sum() == 0
            assert (df["title"].str.strip() == "").sum() == 0
            assert (df["solution"].str.strip() == "").sum() == 0
            assert not df["title"].str.lower().isin(["nan", "null", "none", "n/a"]).any()
            assert not df["solution"].str.lower().isin(["nan", "null", "none", "n/a"]).any()
    except ImportError:
        pass


def test_idempotency(tmp_path: Path) -> None:
    """Assert clean_all_datasets() is strictly idempotent across multiple runs without mutating datasets/."""
    initial_snapshots = {}
    for folder in TARGET_FOLDERS:
        src_dir = DATASETS_DIR / folder
        dst_dir = tmp_path / folder
        shutil.copytree(src_dir, dst_dir, ignore=shutil.ignore_patterns("*.pdf"))
        initial_snapshots[folder] = (src_dir / "cleaned_dataset.csv").read_text(encoding="utf-8")

    clean_all_datasets(str(tmp_path))
    first_run_bytes = {}
    for folder in TARGET_FOLDERS:
        path = tmp_path / folder / "cleaned_dataset.csv"
        assert path.read_text(encoding="utf-8") == initial_snapshots[folder]
        first_run_bytes[folder] = path.read_bytes()

    clean_all_datasets(str(tmp_path))
    for folder in TARGET_FOLDERS:
        path = tmp_path / folder / "cleaned_dataset.csv"
        assert path.read_text(encoding="utf-8") == initial_snapshots[folder]
        assert path.read_bytes() == first_run_bytes[folder]


def test_delimiter_and_quoting_resilience() -> None:
    """Stress-test parse_csv_file on weird delimiters, broken quoting, large text, BOM."""
    with tempfile.TemporaryDirectory() as tmpdir:
        semicolon_csv = os.path.join(tmpdir, "semicolon.csv")
        with open(semicolon_csv, "w", encoding="utf-8", newline="") as f:
            f.write("title;description;solution;difficulty\n")
            f.write('"Two Sum";"Find two numbers that add up to target";"def two_sum():\n    return [0, 1]";"Easy"\n')
            f.write('"Dirty Semi";"Has ; inside ""quotes""";"print("hello; world")";"Medium"\n')

        res = parse_csv_file(semicolon_csv, "TestSkill")
        assert len(res) >= 1
        assert res[0]["title"] == "Two Sum"

        rfc_csv = os.path.join(tmpdir, "rfc.csv")
        with open(rfc_csv, "w", encoding="utf-8", newline="") as f:
            f.write("title;description;solution;difficulty\n")
            f.write('"RFC Test";"Description with ; inside";"print(""hello; world"")";"Medium"\n')
        res_rfc = parse_csv_file(rfc_csv, "TestSkill")
        assert len(res_rfc) == 1
        assert res_rfc[0]["title"] == "RFC Test"
        assert 'print("hello; world")' == res_rfc[0]["solution"]

        tab_csv = os.path.join(tmpdir, "tabs.csv")
        with open(tab_csv, "w", encoding="utf-8", newline="") as f:
            f.write("Question\tAnswer\n")
            f.write("What is Overfitting?\tOverfitting happens when a model learns noise.\n")
            f.write("What is Regularization?\tL1 and L2 penalty terms.\n")

        res_tab = parse_csv_file(tab_csv, "Data Science")
        assert len(res_tab) == 2
        assert res_tab[0]["title"] == "What is Overfitting?"
        assert res_tab[0]["solution"] == "Overfitting happens when a model learns noise."
        assert res_tab[0]["skill"] == "Data Science"

        alias_csv = os.path.join(tmpdir, "aliases.csv")
        with open(alias_csv, "w", encoding="utf-8", newline="") as f:
            f.write("name,reference_solution,difficulty_level\n")
            f.write("LRU Cache,class LRUCache: pass,Hard\n")

        res_alias = parse_csv_file(alias_csv, "System Design")
        assert len(res_alias) == 1
        assert res_alias[0]["title"] == "LRU Cache"
        assert res_alias[0]["solution"] == "class LRUCache: pass"
        assert res_alias[0]["difficulty"] == "Hard"

        bom_csv = os.path.join(tmpdir, "bom.csv")
        with open(bom_csv, "w", encoding="utf-8-sig", newline="") as f:
            f.write("title,solution\n")
            f.write("BOM Title,def bom_solution(): return True\n")

        res_bom = parse_csv_file(bom_csv, "General")
        assert len(res_bom) == 1
        assert res_bom[0]["title"] == "BOM Title"

        latin_csv = os.path.join(tmpdir, "latin.csv")
        with open(latin_csv, "wb") as f:
            f.write(b"title,solution\nCaf\xe9 Problem,def solve(): return 'caf\xe9'\n")

        res_latin = parse_csv_file(latin_csv, "General")
        assert len(res_latin) == 1
        assert "Caf" in res_latin[0]["title"]

        dirty_csv = os.path.join(tmpdir, "dirty.csv")
        with open(dirty_csv, "w", encoding="utf-8", newline="") as f:
            f.write("title,description,solution\n")
            f.write("Valid Title,Desc,Valid Solution\n")
            f.write(",Desc,Missing Title\n")
            f.write("Missing Sol,Desc,\n")
            f.write("NaN,Desc,Valid Solution\n")
            f.write("Valid Title 2,Desc,NaN\n")
            f.write("null,Desc,Valid Solution\n")
            f.write("Valid Title 3,Desc,null\n")
            f.write("None,Desc,Valid Solution\n")
            f.write("Valid Title 4,Desc,None\n")
            f.write("N/A,Desc,Valid Solution\n")
            f.write("   ,Desc,Valid Solution\n")
            f.write("Valid Title 5,Desc,   \n")

        res_dirty = parse_csv_file(dirty_csv, "General")
        assert len(res_dirty) == 1
        assert res_dirty[0]["title"] == "Valid Title"

        huge_csv = os.path.join(tmpdir, "huge.csv")
        huge_sol = "print('x')\n" * 50000
        with open(huge_csv, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["title", "solution"])
            writer.writeheader()
            writer.writerow({"title": "Huge Problem", "solution": huge_sol})

        res_huge = parse_csv_file(huge_csv, "General")
        assert len(res_huge) == 1
        assert res_huge[0]["solution"] == huge_sol.strip()

        empty_csv = os.path.join(tmpdir, "empty.csv")
        Path(empty_csv).write_text("", encoding="utf-8")
        res_empty = parse_csv_file(empty_csv, "General")
        assert len(res_empty) == 0


def test_notebook_parsing_resilience() -> None:
    """Adversarial stress test for parse_ipynb_file."""
    with tempfile.TemporaryDirectory() as tmpdir:
        bad_json = os.path.join(tmpdir, "corrupt.ipynb")
        Path(bad_json).write_text("{ invalid json [ [", encoding="utf-8")
        assert len(parse_ipynb_file(bad_json, "OOPS")) == 0

        empty_json = os.path.join(tmpdir, "empty.ipynb")
        Path(empty_json).write_text("{}", encoding="utf-8")
        assert len(parse_ipynb_file(empty_json, "OOPS")) == 0

        valid_nb_path = os.path.join(tmpdir, "valid.ipynb")
        nb_data = {
            "cells": [
                {
                    "cell_type": "markdown",
                    "source": [
                        "# Problem: Animal Hierarchy\n",
                        "![img](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=)\n",
                        "Define an abstract Animal class with sound method.\n",
                    ],
                },
                {
                    "cell_type": "code",
                    "source": [
                        "class Animal:\n",
                        "    def make_sound(self):\n",
                        "        raise NotImplementedError()\n",
                    ],
                },
                {"cell_type": "markdown", "source": ["## Test Driver Code\n"]},
                {"cell_type": "code", "source": ["a = Animal()\n"]},
                {"cell_type": "code", "source": "def helper_calc(x, y):\n    return x + y\n"},
            ]
        }
        Path(valid_nb_path).write_text(json.dumps(nb_data), encoding="utf-8")

        res_nb = parse_ipynb_file(valid_nb_path, "OOPS")
        assert len(res_nb) == 2
        assert "data:image/png;base64" not in res_nb[0]["description"]
        assert "Animal Hierarchy" in res_nb[0]["title"]
        assert "class Animal" in res_nb[0]["solution"]
        assert "helper_calc" in res_nb[1]["solution"]

        malformed_nb_path = os.path.join(tmpdir, "malformed_cells.ipynb")
        malformed_data = {
            "cells": [
                {"foo": "bar"},
                {"cell_type": "unknown", "source": ["hello"]},
                {"cell_type": "code"},
                {"cell_type": "code", "source": None},
            ]
        }
        Path(malformed_nb_path).write_text(json.dumps(malformed_data), encoding="utf-8")
        assert len(parse_ipynb_file(malformed_nb_path, "OOPS")) == 0


def test_helper_functions_edge_cases() -> None:
    """Edge cases on is_valid_text and clean_markdown_text."""
    invalid_cases = [None, "", "   ", "\t\n\r", "nan", "NaN", "NAN", "null", "Null", "NULL", "none", "None", "n/a", "N/A", "[]"]
    for case in invalid_cases:
        assert not is_valid_text(case)

    valid_cases = ["0", "False", "class NoneClass:", "def null_check():", "NaN_constant = 123", "[1, 2, 3]", "Valid text"]
    for case in valid_cases:
        assert is_valid_text(case)

    sample_md = "# Title Header\n![img](data:image/jpeg;base64,12345)\n**Bold Description**\n* List item\n"
    cleaned = clean_markdown_text(sample_md)
    assert "data:image/jpeg;base64" not in cleaned
    assert "Title Header" in cleaned
    assert "Bold Description" in cleaned


def test_multilingual_and_directory_isolation() -> None:
    """Multilingual unicode preservation, jagged CSV lines, and directory isolation."""
    with tempfile.TemporaryDirectory() as tmpdir:
        unicode_csv = os.path.join(tmpdir, "unicode.csv")
        with open(unicode_csv, "w", encoding="utf-8", newline="") as f:
            f.write("title,description,solution,difficulty\n")
            f.write('"二分探索 (Binary Search)";"数学: ∀ x ∈ ℝ, θ, λ, α 🚀";"def search(nums): return θ";"Hard"\n'.replace(";", ","))

        res_uni = parse_csv_file(unicode_csv, "Math")
        assert len(res_uni) == 1
        assert "二分探索" in res_uni[0]["title"]
        assert "∀ x ∈ ℝ" in res_uni[0]["description"]
        assert "🚀" in res_uni[0]["description"]
        assert "θ" in res_uni[0]["solution"]

        jagged_csv = os.path.join(tmpdir, "jagged.csv")
        with open(jagged_csv, "w", encoding="utf-8", newline="") as f:
            f.write("title,description,solution\n")
            f.write("Valid 1,Desc 1,Sol 1\n")
            f.write("OnlyOneCol\n")
            f.write("Col1,Col2,Col3,Col4,Col5,Col6,Col7\n")
            f.write("Valid 2,Desc 2,Sol 2\n")

        res_jagged = parse_csv_file(jagged_csv, "Test")
        assert len(res_jagged) >= 2
        assert res_jagged[0]["title"] == "Valid 1"
        assert res_jagged[-1]["title"] == "Valid 2"

        test_dir = os.path.join(tmpdir, "Data Structure Questions")
        os.makedirs(os.path.join(test_dir, "nested_dir"), exist_ok=True)
        Path(os.path.join(test_dir, "nested_dir", "nested.csv")).write_text(
            "title,solution\nNested,NestedSol\n", encoding="utf-8"
        )
        Path(os.path.join(test_dir, "notes.txt")).write_text("Some notes\n", encoding="utf-8")
        Path(os.path.join(test_dir, "data.csv")).write_text(
            "title,solution\nValid Problem,def solve(): pass\n", encoding="utf-8"
        )

        summary = clean_directory(test_dir, tmpdir)
        assert summary["written"] == 1
        out_csv = os.path.join(test_dir, "cleaned_dataset.csv")
        assert os.path.exists(out_csv)
        with open(out_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 1
        assert rows[0]["title"] == "Valid Problem"
        assert rows[0]["skill"] == "Data Structures"
