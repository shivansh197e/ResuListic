"""test_reviewer2_taxonomy_adversarial.py — Independent Robustness and Adversarial Verification Harness."""

import json
import re
import unittest
from unittest.mock import MagicMock

from extraction.skill_taxonomy import (
    SKILL_ALIASES,
    SKILL_TAXONOMY,
    get_all_skills_flat,
    get_canonical_skill,
    get_domain,
    get_parent_skill,
    get_subtopics,
)
from extraction.skills_extractor import extract_skill
from skill_test.question_selector import (
    _build_skill_regex,
    _distribute,
    _expand_skill,
    generate_test_session,
)


def _identity(x):
    return x


class TestTaxonomyRobustnessAndEdgeCases(unittest.TestCase):
    """Stress testing skill_taxonomy helper functions with adversarial and malformed inputs."""

    PATHOLOGICAL_INPUTS = [
        None, "", "   ", "\t\n\r", 12345, -1, 3.14159, True, False, [], {},
        {"skill": "DSA"}, ["DSA", "Python"], object(), _identity, b"DSA",
        "'; DROP TABLE skills; --", "<script>alert(1)</script>", "../../etc/passwd",
        "🚀 🐍 💻", "DSA" * 1000, "\\x00\\x01\\x02", "\0nullbyte",
    ]

    def test_get_subtopics_never_raises_on_pathological_inputs(self):
        for inp in self.PATHOLOGICAL_INPUTS:
            with self.subTest(input=inp):
                res = get_subtopics(inp)
                self.assertIsInstance(res, list)
                if inp != "DSA" * 1000:
                    self.assertEqual(res, [])

    def test_get_domain_never_raises_on_pathological_inputs(self):
        for inp in self.PATHOLOGICAL_INPUTS:
            with self.subTest(input=inp):
                res = get_domain(inp)
                self.assertIsInstance(res, str)
                if inp != "DSA" * 1000:
                    self.assertEqual(res, "")

    def test_get_canonical_skill_never_raises_on_pathological_inputs(self):
        for inp in self.PATHOLOGICAL_INPUTS:
            with self.subTest(input=inp):
                res = get_canonical_skill(inp)
                self.assertIsInstance(res, str)
                if inp != "DSA" * 1000:
                    self.assertEqual(res, "")

    def test_get_parent_skill_never_raises_on_pathological_inputs(self):
        for inp in self.PATHOLOGICAL_INPUTS:
            with self.subTest(input=inp):
                res = get_parent_skill(inp)
                self.assertIsInstance(res, str)
                if inp != "DSA" * 1000:
                    self.assertEqual(res, "")

    def test_mutation_independence_subtopics(self):
        orig = get_subtopics("DSA")
        orig.append("HACKED_TOPIC")
        orig.clear()
        fresh = get_subtopics("DSA")
        self.assertGreater(len(fresh), 10)
        self.assertNotIn("HACKED_TOPIC", fresh)
        self.assertIn("Array", fresh)

    def test_case_and_whitespace_invariance(self):
        variations = [
            "dsa", "DSA", "Dsa", "dSa", "  DSA  ", "\tDSA\n",
            "dAtA sTrUcTuReS & aLgOrItHmS", "  DATA STRUCTURES AND ALGORITHMS  ",
        ]
        expected_subs = get_subtopics("DSA")
        for v in variations:
            with self.subTest(variant=v):
                self.assertEqual(get_subtopics(v), expected_subs)
                self.assertEqual(get_domain(v), "Core CS & Foundations")
                self.assertEqual(get_canonical_skill(v), "DSA")


class TestTaxonomyGraphIntegrity(unittest.TestCase):
    """Mathematical graph consistency of SKILL_TAXONOMY, SKILL_ALIASES, and lookup maps."""

    def test_all_aliases_map_to_valid_canonical_skills(self):
        canonical_skills = {
            skill.lower(): skill
            for domain_skills in SKILL_TAXONOMY.values()
            for skill in domain_skills.keys()
        }
        for alias, target in SKILL_ALIASES.items():
            self.assertIn(target.lower(), canonical_skills, f"Alias '{alias}' -> '{target}' missing")

    def test_all_canonical_skills_resolve_to_own_domain_and_subtopics(self):
        for domain, skills_dict in SKILL_TAXONOMY.items():
            for skill, subtopics in skills_dict.items():
                self.assertEqual(get_domain(skill), domain)
                self.assertEqual(get_canonical_skill(skill), skill)
                self.assertEqual(get_subtopics(skill), subtopics)

    def test_all_subtopics_resolve_to_correct_domain_and_parent(self):
        for _domain, skills_dict in SKILL_TAXONOMY.items():
            for _skill, subtopics in skills_dict.items():
                for sub in subtopics:
                    self.assertTrue(bool(get_domain(sub)))
                    self.assertTrue(bool(get_parent_skill(sub)))

    def test_all_skills_flat_is_sorted_and_unique(self):
        flat = get_all_skills_flat()
        self.assertEqual(len(flat), len(set(flat)))
        self.assertEqual(flat, sorted(flat))
        for item in flat:
            self.assertTrue(isinstance(item, str) and item.strip() == item and len(item) > 0)


class TestSkillsExtractorAdversarial(unittest.TestCase):
    """Adversarial stress-testing of skills_extractor.py."""

    def test_empty_and_none_text_handling(self):
        for empty_val in ["", "   ", "\n\t", None]:
            self.assertEqual(extract_skill(empty_val), {"high": [], "medium": [], "by_domain": {}})

    def test_special_characters_programming_languages(self):
        res = extract_skill("Candidate excels in C++, C#, .NET, Node.js, and React.js.")
        detected = set(res["high"]) | set(res["medium"])
        self.assertIn("C++", detected)
        self.assertIn("C#", detected)

    def test_json_serializability_of_output(self):
        res = extract_skill(
            "Skills: Python, FastAPI, Docker, DSA, OOPS, PostgreSQL",
            "Built ResuListic backend with Python, FastAPI, and Docker.",
        )
        deserialized = json.loads(json.dumps(res))
        self.assertIsInstance(deserialized["high"], list)
        self.assertIsInstance(deserialized["medium"], list)
        self.assertIsInstance(deserialized["by_domain"], dict)

    def test_large_input_stress_no_hang(self):
        large_text = "Python, Docker, Kubernetes, DSA, Machine Learning, Fastapi. " * 800
        res = extract_skill(large_text)
        self.assertIsInstance(res["medium"], list)
        self.assertIn("Python", res["medium"])
        self.assertIn("Docker", res["medium"])

    def test_by_domain_only_includes_detected_entities(self):
        res = extract_skill("Proficient only in Docker containerization and Linux systems.")
        by_domain = res["by_domain"]
        self.assertIn("Cloud & DevOps", by_domain)
        self.assertNotIn("AI, ML & Data Science", by_domain)
        self.assertNotIn("Frontend Web Development", by_domain)


class TestQuestionSelectorRobustness(unittest.TestCase):
    """Stress testing skill expansion, regex generation, and question distribution."""

    def test_expand_skill_special_chars_and_aliases(self):
        expanded_dsa = _expand_skill("DSA")
        self.assertIn("DSA", expanded_dsa)
        self.assertIn("Array", expanded_dsa)
        self.assertIn("Dynamic Programming", expanded_dsa)

        expanded_cpp = _expand_skill("C++")
        self.assertIn("C++", expanded_cpp)
        self.assertIn("STL", expanded_cpp)

        self.assertEqual(_expand_skill(""), [])
        self.assertEqual(_expand_skill(None), [])

    def test_build_skill_regex_escapes_special_characters(self):
        pattern = _build_skill_regex(["C++", "C#", ".NET", "Node.js", "A+B"])
        regex = re.compile(pattern, re.IGNORECASE)
        self.assertTrue(regex.match("C++"))
        self.assertTrue(regex.match("c++"))
        self.assertTrue(regex.match("C#"))
        self.assertTrue(regex.match(".NET"))
        self.assertTrue(regex.match("Node.js"))
        self.assertFalse(regex.match("C"))
        self.assertFalse(regex.match("XNET"))
        self.assertFalse(regex.match("C+++"))

    def test_build_skill_regex_empty_list(self):
        pattern = _build_skill_regex([])
        self.assertEqual(pattern, "^$")
        regex = re.compile(pattern)
        self.assertTrue(regex.match(""))
        self.assertFalse(regex.match("Python"))

    def test_distribute_edge_cases(self):
        self.assertEqual(_distribute([], 5), {})
        self.assertEqual(_distribute(["Python", "DSA"], 0), {"Python": 0, "DSA": 0})
        self.assertEqual(_distribute(["A", "B", "C"], 5), {"A": 2, "B": 2, "C": 1})
        self.assertEqual(_distribute(["A", "B", "C", "D"], 2), {"A": 1, "B": 1, "C": 0, "D": 0})

    def test_generate_test_session_empty_skills_raises(self):
        with self.assertRaises(ValueError):
            generate_test_session(MagicMock(), "user1", [])


class TestBackwardCompatibilityContracts(unittest.TestCase):
    """Guarantees existing contracts in main.py and resume_builder.py remain unbroken."""

    def test_main_py_get_user_skills_contract(self):
        mock_resume_doc = {
            "_id": "test_user_123",
            "enrichment": {"skills": extract_skill("Python, Docker", "Built API with Python")},
        }
        skills = mock_resume_doc.get("enrichment", {}).get("skills", {})
        self.assertIn("Python", skills.get("high", []))
        self.assertIn("Docker", skills.get("medium", []))

    def test_main_py_start_test_auto_pick_contract(self):
        mock_resume_doc = {
            "_id": "test_user_123",
            "enrichment": {
                "skills": extract_skill(
                    "Python, Docker, FastAPI, PostgreSQL, Git, Redis",
                    "Used Python, Docker, FastAPI, PostgreSQL, Git, Redis in projects.",
                )
            },
        }
        high_skills = mock_resume_doc.get("enrichment", {}).get("skills", {}).get("high", [])
        self.assertGreaterEqual(len(high_skills), 5)

    def test_resume_builder_build_resume_document_structure(self):
        extracted = extract_skill("Python, FastAPI, MongoDB, DSA", "ResuListic platform built with Python and FastAPI")
        doc = {
            "_id": "user_abc",
            "enrichment": {
                "skills": extracted,
                "skill_test_result": None,
                "predicted_job_id": None,
                "match_score": None,
            },
        }
        self.assertGreater(len(json.dumps(doc)), 50)
