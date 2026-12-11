"""Programmatic verification suite for ResuListic ETL ingestion against live MongoDB Atlas."""

import os

import pytest
from dotenv import load_dotenv
from pymongo import MongoClient

from schema.question_schema import CodingQuestionDoc, SolutionDoc
from skill_test.question_selector import generate_test_session

load_dotenv()


@pytest.mark.requires_mongo
def test_ingestion_acceptance():
    if os.getenv("RUN_LIVE_TESTS") != "1":
        pytest.skip("Set RUN_LIVE_TESTS=1 and MONGODB_URI to run live ingestion acceptance checks.")
    uri = os.getenv("MONGODB_URI")
    assert uri, "MONGODB_URI environment variable must be set"
    client = MongoClient(uri)
    db = client["resulistic_db"]

    expected_datasets = {
        "OOPS": {"mod": 8, "hard": 4, "total": 12},
        "System Design": {"mod": 3, "hard": 2, "total": 5},
        "Data Science": {"mod": 100, "hard": 42, "total": 142},
        "Software Engineering": {"mod": 98, "hard": 76, "total": 174},
    }

    ingested_sum = 0
    for skill, exp in expected_datasets.items():
        m_count = db.questions_moderate.count_documents({"skill": skill})
        h_count = db.questions_hard.count_documents({"skill": skill})
        total = m_count + h_count
        ingested_sum += total
        assert m_count == exp["mod"]
        assert h_count == exp["hard"]
        assert total == exp["total"]
    assert ingested_sum == 333

    for d in ("Data Structures", "Data Science", "Software Engineering", "OOPS", "System Design"):
        assert db.questions_moderate.count_documents({"skill": d}) > 0
        assert db.questions_hard.count_documents({"skill": d}) > 0
        assert db.solutions.count_documents({"skill": d}) > 0

    sols_map = {(s["skill"], s["index"], s["difficulty"]): s for s in db.solutions.find()}
    for col_name, diff in [("questions_moderate", "moderate"), ("questions_hard", "hard")]:
        for doc in db[col_name].find():
            sol = sols_map.get((doc.get("skill"), doc.get("index"), diff))
            assert sol is not None and sol.get("reference_solution")

    for skill in expected_datasets.keys():
        for coll, diff in [(db.questions_moderate, "moderate"), (db.questions_hard, "hard")]:
            for doc in coll.find({"skill": skill}):
                q_model = CodingQuestionDoc(
                    skill=doc["skill"], index=doc["index"], title=doc["title"], description=doc["description"],
                    source=doc.get("source", "manual"), source_url=doc.get("source_url", ""), tags=doc.get("tags", []),
                )
                assert len(q_model.title) > 0
                sol_raw = sols_map[(skill, doc["index"], diff)]
                s_model = SolutionDoc(
                    skill=sol_raw["skill"], index=sol_raw["index"], difficulty=sol_raw["difficulty"],
                    reference_solution=sol_raw["reference_solution"], explanation=sol_raw.get("explanation", ""),
                )
                assert len(s_model.reference_solution) > 0

    for skill in ("OOPS", "Datascience", "System Design", "mix skill"):
        session = generate_test_session(db, f"verify_{skill}_user", [skill])
        questions = session["frontend_payload"]["questions"]
        assert len(questions) == 25
        assert len([q for q in questions if q.get("question_type") == "mcq"]) == 20
        coding = [q for q in questions if q.get("question_type") == "coding"]
        assert len(coding) == 5
        assert len([q for q in coding if q.get("difficulty") == "moderate"]) == 3
        assert len([q for q in coding if q.get("difficulty") == "hard"]) == 2
