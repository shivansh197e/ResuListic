"""Comprehensive Backend & Data Review Suite for mock_session, /api/submit-test, and review filters."""

import main
from skill_test.mock_session import (
    CANONICAL_CODING_BENCHMARKS,
    CANONICAL_MCQ_EXPLANATIONS,
    build_mock_session,
    finalize_mock_session,
)
from tests.conftest import authenticate_test_client


def _run_filters(reviews):
    def filter_items(items, f):
        res = []
        for idx, item in enumerate(items):
            q_idx = item.get("q_index", idx)
            q_type = item.get("question_type") or item.get("type") or ("coding" if int(q_idx) >= 20 else "mcq")
            if f == "incorrect":
                if not item.get("is_correct", False):
                    res.append(item)
            elif f == "mcq":
                if q_type == "mcq":
                    res.append(item)
            elif f == "coding":
                if q_type != "mcq":
                    res.append(item)
            else:
                res.append(item)
        return res

    return (
        len(filter_items(reviews, "all")),
        len(filter_items(reviews, "mcq")),
        len(filter_items(reviews, "coding")),
        len(filter_items(reviews, "incorrect")),
    )


def test_mock_session_canonical_explanations_and_benchmarks():
    assert len(CANONICAL_MCQ_EXPLANATIONS) == 20
    for idx in range(20):
        assert idx in CANONICAL_MCQ_EXPLANATIONS
        assert len(CANONICAL_MCQ_EXPLANATIONS[idx]) > 20

    expected_coding = {
        20: ("Two Sum", "moderate", 10.0, "O(N)", "O(N)"),
        21: ("Valid Parentheses", "moderate", 10.0, "O(N)", "O(N)"),
        22: ("Maximum Subarray", "moderate", 10.0, "O(N)", "O(1)"),
        23: ("Longest Palindromic Substring", "hard", 25.0, "O(N²)", "O(1)"),
        24: ("Word Break", "hard", 25.0, "O(N² · K)", "O(N)"),
    }
    assert len(CANONICAL_CODING_BENCHMARKS) == 5
    for idx, (title, diff, marks, time_c, space_c) in expected_coding.items():
        bench = CANONICAL_CODING_BENCHMARKS[idx]
        assert bench["title"] == title
        assert bench["difficulty"] == diff
        assert bench["marks"] == marks
        assert bench["time_complexity"] == time_c
        assert bench["space_complexity"] == space_c
        assert "def solution" in bench["reference_solution"]
        assert len(bench["explanation"]) > 20

    sess = finalize_mock_session(build_mock_session("test_reviewer_user"))
    assert len(sess["frontend_payload"]["questions"]) == 25
    assert len(sess["evaluation_key"]) == 25
    assert sum(q.get("marks", 0) for q in sess["frontend_payload"]["questions"]) == 100


def test_submit_test_perfect_partial_empty_and_adversarial():
    client, uid, csrf = authenticate_test_client("rev10_1@example.com")
    headers = {"X-CSRF-Token": csrf}

    # Scenario A: Full perfect submission
    sess = finalize_mock_session(build_mock_session(uid))
    main._mock_sessions[sess["session_id"]] = sess
    answers_perfect = [
        {"q_index": i, "user_answer": sess["evaluation_key"][str(i)]["correct_answer"]}
        for i in range(20)
    ] + [
        {"q_index": i, "user_answer": CANONICAL_CODING_BENCHMARKS[i]["reference_solution"]}
        for i in range(20, 25)
    ]

    resp = client.post(
        "/api/submit-test",
        json={"session_id": sess["session_id"], "user_id": uid, "answers": answers_perfect},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "submitted"
    assert len(data["answer_review"]) == 25
    assert data["score"] == 100.0
    assert data["mcq_marks"] == 20.0
    assert data["moderate_marks"] == 30.0
    assert data["hard_marks"] == 50.0
    assert _run_filters(data["answer_review"]) == (25, 20, 5, 0)

    # Re-submission -> 409
    resp_dup = client.post(
        "/api/submit-test",
        json={"session_id": sess["session_id"], "user_id": uid, "answers": []},
        headers=headers,
    )
    assert resp_dup.status_code == 409

    # Scenario B: Partial submission
    sess_b = finalize_mock_session(build_mock_session(uid))
    main._mock_sessions[sess_b["session_id"]] = sess_b
    resp_b = client.post(
        "/api/submit-test",
        json={
            "session_id": sess_b["session_id"],
            "user_id": uid,
            "answers": [
                {"q_index": 0, "user_answer": sess_b["evaluation_key"]["0"]["correct_answer"]},
                {"q_index": 1, "user_answer": "WRONG_ANSWER"},
                {"q_index": 20, "user_answer": CANONICAL_CODING_BENCHMARKS[20]["reference_solution"]},
            ],
        },
        headers=headers,
    )
    assert resp_b.status_code == 200
    review_b = resp_b.json()["answer_review"]
    assert len(review_b) == 25
    assert _run_filters(review_b) == (25, 20, 5, 23)

    # Scenario C: Empty submission & adversarial duplicates / invalid index
    sess_c = finalize_mock_session(build_mock_session(uid))
    main._mock_sessions[sess_c["session_id"]] = sess_c
    resp_d1 = client.post(
        "/api/submit-test",
        json={"session_id": sess_c["session_id"], "user_id": uid, "answers": [{"q_index": 0, "user_answer": "A"}, {"q_index": 0, "user_answer": "B"}]},
        headers=headers,
    )
    assert resp_d1.status_code == 400
    resp_d2 = client.post(
        "/api/submit-test",
        json={"session_id": sess_c["session_id"], "user_id": uid, "answers": [{"q_index": 999, "user_answer": "A"}]},
        headers=headers,
    )
    assert resp_d2.status_code == 400

    resp_c = client.post(
        "/api/submit-test",
        json={"session_id": sess_c["session_id"], "user_id": uid, "answers": []},
        headers=headers,
    )
    assert resp_c.status_code == 200
    assert resp_c.json()["score"] == 0.0
    assert _run_filters(resp_c.json()["answer_review"]) == (25, 20, 5, 25)
