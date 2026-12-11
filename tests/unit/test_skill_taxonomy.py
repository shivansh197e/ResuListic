"""test_skill_taxonomy.py — Comprehensive Automated Test Suite for 3-Level Skill Taxonomy."""

import unittest

from extraction.skill_taxonomy import (
    SKILL_TAXONOMY,
    get_all_skills_flat,
    get_canonical_skill,
    get_domain,
    get_parent_skill,
    get_subtopics,
)
from extraction.skills_extractor import SKILL_PATTERNS, extract_skill


class TestSkillTaxonomyStructure(unittest.TestCase):
    """Tier 1: Taxonomy Structure & Mathematical Invariants."""

    EXPECTED_DOMAINS = {
        "Core CS & Foundations",
        "Programming Languages",
        "Frontend Web Development",
        "Backend Web Development",
        "Databases & Storage",
        "Cloud & DevOps",
        "AI, ML & Data Science",
        "Mobile Development",
        "Software Engineering & Practices",
    }

    def test_taxonomy_has_exactly_9_core_domains(self):
        self.assertEqual(len(SKILL_TAXONOMY), 9)
        self.assertEqual(set(SKILL_TAXONOMY.keys()), self.EXPECTED_DOMAINS)

    def test_taxonomy_has_over_50_resume_skills(self):
        total_skills = sum(len(skills) for skills in SKILL_TAXONOMY.values())
        self.assertGreater(total_skills, 50)

    def test_each_domain_has_multiple_skills(self):
        for domain, skills in SKILL_TAXONOMY.items():
            self.assertGreaterEqual(len(skills), 3, f"Domain '{domain}' has fewer than 3 skills")

    def test_all_skills_have_non_empty_subtopics(self):
        for domain, skills in SKILL_TAXONOMY.items():
            for skill, subtopics in skills.items():
                self.assertIsInstance(subtopics, list)
                self.assertGreater(len(subtopics), 0, f"Skill '{skill}' in '{domain}' has empty subtopics")
                for topic in subtopics:
                    self.assertIsInstance(topic, str)
                    self.assertTrue(topic.strip())

    def test_skill_names_are_unique_across_domains(self):
        seen_skills = set()
        for domain, skills in SKILL_TAXONOMY.items():
            for skill in skills.keys():
                self.assertNotIn(skill.lower(), seen_skills, f"Duplicate skill '{skill}' in '{domain}'")
                seen_skills.add(skill.lower())


class TestGetSubtopics(unittest.TestCase):
    """Tier 2: get_subtopics Behavior and Verification."""

    def test_dsa_returns_core_algorithmic_topics(self):
        subtopics = get_subtopics("DSA")
        for topic in ("Array", "Dynamic Programming", "Tree", "Graph", "String", "Linked List", "Binary Search", "Sorting", "Stack", "Queue"):
            self.assertIn(topic, subtopics)

    def test_oop_returns_core_principles(self):
        subtopics = get_subtopics("OOP")
        for topic in ("Inheritance", "Polymorphism", "Encapsulation", "Abstraction", "SOLID Principles", "Design Patterns"):
            self.assertIn(topic, subtopics)

    def test_system_design_returns_architectural_topics(self):
        subtopics = get_subtopics("System Design")
        for topic in ("High-Level Design", "Microservices", "Load Balancing", "Caching", "Sharding", "CAP Theorem"):
            self.assertIn(topic, subtopics)

    def test_subtopics_returns_new_list_copy(self):
        subtopics1 = get_subtopics("DSA")
        subtopics1.append("TestMutationTopic")
        subtopics2 = get_subtopics("DSA")
        self.assertNotIn("TestMutationTopic", subtopics2)


class TestSkillAliasesAndCaseInsensitivity(unittest.TestCase):
    """Tier 3: Case-Insensitivity & Alias Resolution."""

    def test_case_insensitive_lookups(self):
        expected_dsa = get_subtopics("DSA")
        for variant in ("dsa", "Dsa", "DSA ", "  dsa  "):
            self.assertEqual(get_subtopics(variant), expected_dsa)

        expected_python = get_subtopics("Python")
        self.assertEqual(get_subtopics("python"), expected_python)
        self.assertEqual(get_subtopics("PYTHON"), expected_python)

        expected_fastapi = get_subtopics("FastAPI")
        self.assertEqual(get_subtopics("fastapi"), expected_fastapi)
        self.assertEqual(get_subtopics("FASTAPI"), expected_fastapi)

        expected_docker = get_subtopics("Docker")
        self.assertEqual(get_subtopics("docker"), expected_docker)
        self.assertEqual(get_subtopics("DOCKER"), expected_docker)

    def test_alias_resolution_core_cs(self):
        expected_dsa = get_subtopics("DSA")
        for alias in ("Data Structures and Algorithms", "Data Structures & Algorithms", "data structures and algorithms", "Algorithms"):
            self.assertEqual(get_subtopics(alias), expected_dsa)

        expected_oop = get_subtopics("OOP")
        for alias in ("OOPS", "oops", "Object-Oriented Programming"):
            self.assertEqual(get_subtopics(alias), expected_oop)

        expected_sd = get_subtopics("System Design")
        self.assertEqual(get_subtopics("system design"), expected_sd)
        self.assertEqual(get_subtopics("sys design"), expected_sd)

        expected_os = get_subtopics("Operating Systems")
        self.assertEqual(get_subtopics("OS"), expected_os)
        self.assertEqual(get_subtopics("os"), expected_os)

        expected_cn = get_subtopics("Computer Networks")
        self.assertEqual(get_subtopics("CN"), expected_cn)
        self.assertEqual(get_subtopics("cn"), expected_cn)

    def test_alias_resolution_cloud_devops_and_ai(self):
        expected_k8s = get_subtopics("Kubernetes")
        for alias in ("K8s", "k8s", "kube"):
            self.assertEqual(get_subtopics(alias), expected_k8s)

        expected_ml = get_subtopics("Machine Learning")
        self.assertEqual(get_subtopics("ML"), expected_ml)
        self.assertEqual(get_subtopics("ml"), expected_ml)

        self.assertEqual(get_subtopics("DL"), get_subtopics("Deep Learning"))
        self.assertEqual(get_subtopics("NLP"), get_subtopics("Natural Language Processing"))

        expected_llm = get_subtopics("Large Language Models")
        self.assertEqual(get_subtopics("LLM"), expected_llm)
        self.assertEqual(get_subtopics("GenAI"), expected_llm)

    def test_unknown_and_invalid_inputs(self):
        for bad in ("NonExistentSkillFooBar", "", "   ", None, 12345):
            self.assertEqual(get_subtopics(bad), [])


class TestGetDomain(unittest.TestCase):
    """Tier 4: get_domain Resolution for Skills, Aliases, and Subtopics."""

    def test_canonical_skill_domains(self):
        self.assertEqual(get_domain("DSA"), "Core CS & Foundations")
        self.assertEqual(get_domain("OOP"), "Core CS & Foundations")
        self.assertEqual(get_domain("Python"), "Programming Languages")
        self.assertEqual(get_domain("React"), "Frontend Web Development")
        self.assertEqual(get_domain("FastAPI"), "Backend Web Development")
        self.assertEqual(get_domain("PostgreSQL"), "Databases & Storage")
        self.assertEqual(get_domain("Docker"), "Cloud & DevOps")
        self.assertEqual(get_domain("Machine Learning"), "AI, ML & Data Science")
        self.assertEqual(get_domain("Flutter"), "Mobile Development")
        self.assertEqual(get_domain("Git"), "Software Engineering & Practices")

    def test_alias_domains(self):
        self.assertEqual(get_domain("dsa"), "Core CS & Foundations")
        self.assertEqual(get_domain("Data Structures & Algorithms"), "Core CS & Foundations")
        self.assertEqual(get_domain("OOPS"), "Core CS & Foundations")
        self.assertEqual(get_domain("k8s"), "Cloud & DevOps")
        self.assertEqual(get_domain("ML"), "AI, ML & Data Science")
        self.assertEqual(get_domain("Postgres"), "Databases & Storage")
        self.assertEqual(get_domain("NodeJS"), "Backend Web Development")

    def test_subtopic_domains(self):
        self.assertEqual(get_domain("Array"), "Core CS & Foundations")
        self.assertEqual(get_domain("Dynamic Programming"), "Core CS & Foundations")
        self.assertEqual(get_domain("JSX"), "Frontend Web Development")
        self.assertEqual(get_domain("Pydantic Models"), "Backend Web Development")
        self.assertEqual(get_domain("ACID Compliance"), "Databases & Storage")
        self.assertEqual(get_domain("Pods"), "Cloud & DevOps")
        self.assertEqual(get_domain("Transformers"), "AI, ML & Data Science")
        self.assertEqual(get_domain("Widgets (Stateless & Stateful)"), "Mobile Development")
        self.assertEqual(get_domain("TDD (Test-Driven Development)"), "Software Engineering & Practices")

    def test_unknown_and_invalid_domains(self):
        for bad in ("NonExistentSkill", "", "   ", None, 999):
            self.assertEqual(get_domain(bad), "")


class TestGetAllSkillsFlat(unittest.TestCase):
    """Tier 5: get_all_skills_flat Completeness, Ordering & Canonical Helpers."""

    def test_flat_list_properties(self):
        flat = get_all_skills_flat()
        self.assertIsInstance(flat, list)
        self.assertGreater(len(flat), 100)
        self.assertEqual(len(flat), len(set(flat)))
        self.assertEqual(flat, sorted(flat))

    def test_contains_core_skills_and_aliases(self):
        flat_set = set(get_all_skills_flat())
        for required in [
            "DSA", "OOP", "OOPS", "Data Structures & Algorithms",
            "Python", "FastAPI", "React", "Docker", "Kubernetes", "K8s",
            "Array", "Dynamic Programming", "Tree", "PostgreSQL",
        ]:
            self.assertIn(required, flat_set)

    def test_canonical_and_parent_helpers(self):
        self.assertEqual(get_canonical_skill("OOPS"), "OOP")
        self.assertEqual(get_canonical_skill("k8s"), "Kubernetes")
        self.assertEqual(get_canonical_skill("DSA"), "DSA")
        self.assertEqual(get_canonical_skill("nonexistent"), "")
        self.assertEqual(get_canonical_skill(None), "")

        self.assertEqual(get_parent_skill("Array"), "DSA")
        self.assertEqual(get_parent_skill("Inheritance"), "OOP")
        self.assertEqual(get_parent_skill("Pydantic Models"), "FastAPI")
        self.assertEqual(get_parent_skill("nonexistent"), "")
        self.assertEqual(get_parent_skill(None), "")


class TestSkillsExtractorIntegration(unittest.TestCase):
    """Tier 6: skills_extractor Integration & R2 Acceptance Checks."""

    def test_extract_skill_four_core_skills(self):
        res = extract_skill("DSA, OOPS, Python, Docker")
        self.assertIn("high", res)
        self.assertIn("medium", res)
        self.assertIn("by_domain", res)

        all_detected = set(res["high"]) | set(res["medium"])
        for s in ("DSA", "OOPS", "Python", "Docker"):
            self.assertIn(s, all_detected)

        by_domain = res["by_domain"]
        self.assertEqual(
            set(by_domain.keys()),
            {"Core CS & Foundations", "Programming Languages", "Cloud & DevOps"},
        )
        self.assertIn("DSA", by_domain["Core CS & Foundations"])
        self.assertIn("Array", by_domain["Core CS & Foundations"]["DSA"])
        self.assertIn("Dynamic Programming", by_domain["Core CS & Foundations"]["DSA"])
        self.assertIn("OOP", by_domain["Core CS & Foundations"])
        self.assertIn("Inheritance", by_domain["Core CS & Foundations"]["OOP"])
        self.assertIn("Polymorphism", by_domain["Core CS & Foundations"]["OOP"])
        self.assertIn("Python", by_domain["Programming Languages"])
        self.assertIn("Generators", by_domain["Programming Languages"]["Python"])
        self.assertIn("Docker", by_domain["Cloud & DevOps"])
        self.assertIn("Containerization", by_domain["Cloud & DevOps"]["Docker"])

    def test_extract_skill_cross_section_priority(self):
        res = extract_skill(
            "DSA, Python, Docker",
            "Engineered ResuListic using Python and Docker containerization.",
        )
        self.assertIn("Python", res["high"])
        self.assertIn("Docker", res["high"])
        self.assertIn("DSA", res["medium"])
        self.assertNotIn("DSA", res["high"])

    def test_extract_skill_empty_and_noise(self):
        self.assertEqual(extract_skill(""), {"high": [], "medium": [], "by_domain": {}})
        res_noise = extract_skill("This is a simple narrative sentence without any technical words.")
        self.assertEqual(res_noise, {"high": [], "medium": [], "by_domain": {}})


class TestPipelineCrossIntegration(unittest.TestCase):
    """Tier 7: Cross-Module Invariants & Compatibility with Test Runner."""

    def test_dsa_subtopics_match_database_tags(self):
        dsa_topics = set(get_subtopics("DSA"))
        mongo_tags = {"Array", "String", "Linked List", "Tree", "Dynamic Programming", "Binary Search", "Backtracking", "Hash Table"}
        self.assertGreaterEqual(len(dsa_topics.intersection(mongo_tags)), 5)

    def test_skill_patterns_contains_taxonomy_flat_skills(self):
        skill_patterns_set = {p.lower() for p in SKILL_PATTERNS}
        for sample in ("dsa", "oops", "dynamic programming", "fastapi", "docker"):
            self.assertIn(sample, skill_patterns_set)
