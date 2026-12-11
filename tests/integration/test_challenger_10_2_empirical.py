"""Empirical Adversarial Stress Test Suite for Step 4 Test Solutions & Answer Review."""

import main
from skill_test.mock_session import (
    CANONICAL_CODING_BENCHMARKS,
    build_mock_session,
    finalize_mock_session,
)
from tests.conftest import authenticate_test_client


def filter_reviews(items, filter_name):
    """Simulates static/index.html filter logic."""
    res = []
    for idx, item in enumerate(items):
        q_idx = item.get("q_index")
        if q_idx is None:
            q_idx = idx
        else:
            try:
                q_idx = int(q_idx)
            except Exception:
                q_idx = idx
        q_type = item.get("question_type") or item.get("type") or ("coding" if q_idx >= 20 else "mcq")
        if filter_name == "incorrect":
            if not item.get("is_correct", False):
                res.append(item)
        elif filter_name == "mcq":
            if q_type == "mcq":
                res.append(item)
        elif filter_name == "coding":
            if q_type != "mcq":
                res.append(item)
        else:
            res.append(item)
    return res


def test_submit_0_answers():
    client, uid, csrf = authenticate_test_client("c10_2_zero@example.com")
    sess_0 = finalize_mock_session(build_mock_session(uid))
    main._mock_sessions[sess_0["session_id"]] = sess_0

    resp_0 = client.post(
        "/api/submit-test",
        json={"session_id": sess_0["session_id"], "user_id": uid, "answers": []},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp_0.status_code == 200
    review_0 = resp_0.json().get("answer_review", [])
    assert len(review_0) == 25
    assert len(filter_reviews(review_0, "all")) == 25
    assert len(filter_reviews(review_0, "mcq")) == 20
    assert len(filter_reviews(review_0, "coding")) == 5
    assert len(filter_reviews(review_0, "incorrect")) == 25


def test_submit_1_mcq_answer():
    client, uid, csrf = authenticate_test_client("c10_2_one@example.com")
    sess_1 = finalize_mock_session(build_mock_session(uid))
    main._mock_sessions[sess_1["session_id"]] = sess_1

    resp_1 = client.post(
        "/api/submit-test",
        json={"session_id": sess_1["session_id"], "user_id": uid, "answers": [{"q_index": 0, "user_answer": "A"}]},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp_1.status_code == 200
    review_1 = resp_1.json().get("answer_review", [])
    assert len(review_1) == 25
    assert len(filter_reviews(review_1, "all")) == 25
    assert len(filter_reviews(review_1, "mcq")) == 20
    assert len(filter_reviews(review_1, "coding")) == 5
    assert len(filter_reviews(review_1, "incorrect")) == 24


def test_submit_1_coding_answer_q20():
    client, uid, csrf = authenticate_test_client("c10_2_code1@example.com")
    sess_code1 = finalize_mock_session(build_mock_session(uid))
    main._mock_sessions[sess_code1["session_id"]] = sess_code1

    two_sum_code = CANONICAL_CODING_BENCHMARKS[20]["reference_solution"]
    resp_code1 = client.post(
        "/api/submit-test",
        json={"session_id": sess_code1["session_id"], "user_id": uid, "answers": [{"q_index": 20, "user_answer": two_sum_code}]},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp_code1.status_code == 200
    review_c1 = resp_code1.json().get("answer_review", [])
    assert len(review_c1) == 25
    q20 = review_c1[20]
    assert q20.get("question_type") == "coding"
    assert q20.get("max_marks") == 10.0
    assert q20.get("time_complexity")
    assert q20.get("space_complexity")
    assert len(filter_reviews(review_c1, "coding")) == 5


def test_submit_all_25_answers_and_review_schema():
    client, uid, csrf = authenticate_test_client("c10_2_all25@example.com")
    sess_25 = finalize_mock_session(build_mock_session(uid))
    main._mock_sessions[sess_25["session_id"]] = sess_25

    answers_25 = [
        {"q_index": i, "user_answer": sess_25["evaluation_key"][str(i)]["correct_answer"]}
        for i in range(20)
    ] + [
        {"q_index": i, "user_answer": CANONICAL_CODING_BENCHMARKS[i]["reference_solution"]}
        for i in range(20, 25)
    ]

    resp_25 = client.post(
        "/api/submit-test",
        json={"session_id": sess_25["session_id"], "user_id": uid, "answers": answers_25},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp_25.status_code == 200
    review_25 = resp_25.json().get("answer_review", [])
    assert len(review_25) == 25

    for i in range(20):
        item = review_25[i]
        assert item.get("question_type") == "mcq"
        assert item.get("correct_answer")
        assert len(item.get("explanation", "")) > 10
        assert item.get("max_marks") == 1.0 and item.get("marks") == 1.0

    for i in range(20, 25):
        item = review_25[i]
        is_hard = i >= 23
        assert item.get("question_type") == "coding"
        assert "def solution" in item.get("reference_solution", "")
        assert len(item.get("explanation", "")) > 10
        assert item.get("time_complexity")
        assert item.get("space_complexity")
        assert item.get("difficulty") == ("hard" if is_hard else "moderate")
        assert item.get("max_marks") == (25.0 if is_hard else 10.0)

    assert len(filter_reviews(review_25, "all")) == 25
    assert len(filter_reviews(review_25, "mcq")) == 20
    assert len(filter_reviews(review_25, "coding")) == 5


def test_real_start_test_to_submit_test_lifecycle():
    client, uid, csrf = authenticate_test_client("c10_2_life@example.com")
    start_resp = client.post(
        "/api/start-test",
        json={"user_id": uid, "selected_skills": ["Algorithms", "Python"], "mode": "mock"},
        headers={"X-CSRF-Token": csrf},
    )
    assert start_resp.status_code == 200
    start_payload = start_resp.json()
    sid = start_payload["session_id"]
    assert len(start_payload["questions"]) == 25

    sub_real = client.post(
        "/api/submit-test",
        json={
            "session_id": sid,
            "user_id": uid,
            "answers": [
                {"q_index": 0, "user_answer": "A"},
                {"q_index": 20, "user_answer": CANONICAL_CODING_BENCHMARKS[20]["reference_solution"]},
            ],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert sub_real.status_code == 200
    real_review = sub_real.json().get("answer_review", [])
    assert len(real_review) == 25
    assert real_review[20].get("question_type") == "coding"
    assert real_review[20].get("max_marks") == 10.0
