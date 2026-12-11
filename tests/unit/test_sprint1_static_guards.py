"""Static black-box regression guards for Sprint 1 R1-R5 deliverables."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_r3_frontend_p1_fixes_in_static_spa():
    """Verify all R3 frontend P1 fixes in static/index.html and static/auth.js."""
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    auth_js = (ROOT / "static" / "auth.js").read_text(encoding="utf-8")

    # 1. contact.links safely flattened
    assert "Object.values(c.links).flat()" in html

    # 2. Experience tier keys aligned with predictor.py
    assert "['fresher', 'Fresher (0-1 yrs)']" in html
    assert "['early_career', 'Early Career (1-3 yrs)']" in html
    assert "['mid_level', 'Mid-Level (3-6 yrs)']" in html
    assert "['mid', 'Mid-Level" not in html
    assert "['senior', 'Senior" not in html

    # 3. fmtQ must not split HTML entities on semicolons
    assert ".replace(/;\\s*(?=\\S)/g" not in html

    # 4. handleRunJudge race guard & re-query button & currentIndex gate
    assert "if (S.evaluating) return;" in html
    assert "const curBtn = $('btn-run-judge');" in html
    assert "if (S.currentIndex === i) html('eval-result-slot'" in html

    # 5. No 409/error fake 94% / S+ fallback scores
    assert "score_percentage: 94" not in html
    assert "Exceptional mastery demonstrated" not in html
    m_stage4 = re.search(r"const getStage4Metrics\s*=\s*\(\)\s*=>\s*\{.*?\n\};", html, re.S)
    assert m_stage4 is not None
    assert "BENCHMARK_25_REVIEW" not in m_stage4.group(0)
    assert "if (!S.quizResults) {" in html
    assert "showErrorPage(err, 'Already Submitted'" in html
    assert "S.predictionError" in html
    assert "S.salaryError" in html

    # 6. getCookie uses slice(n.length + 1) instead of split('=')[1]
    assert ".slice(n.length + 1)" in html
    assert ".split('=')[1]" not in html

    # 7. FastAPI 422 array errors formatted cleanly
    assert "Array.isArray(d0)" in html
    assert "fmtDetail(" in html

    # 8. Server clock offset & 10-minute /api/auth/ping heartbeat
    assert "S.clockOffsetMs" in html
    assert "serverNowMs" in html
    assert "api.authPing" in html
    assert "600000" in html
    assert "/api/auth/ping" in auth_js

    # 9. Plaintext password DOM echo removed
    assert 'value="${esc(S.authPass' not in auth_js
    assert 'value="${esc(S.suPass' not in auth_js

    # 10. Marketing opt-in unchecked by default
    assert "mktOpt: false" in html
    assert "S.mktOpt !== false" not in auth_js
    assert "Boolean(S.mktOpt) ? 'checked' : ''" in auth_js

    # 11. .err-b, .t-act, var(--border-strong), and sticky header offsets
    assert ".err-b{" in html or ".err-b {" in html
    assert ".t-act{" in html or ".t-act {" in html
    assert "#080E1C" not in auth_js
    assert "#080E1C" not in html
    assert "var(--border-strong)" in auth_js
    assert "--nav-h" in html
    assert "--step-h" in html


def test_r4_repo_hygiene_and_docs_sync():
    """Verify R4 deletions, dynamic DB host resolution, and synchronized docs."""
    crud_py = (ROOT / "scripts" / "test_db_crud.py").read_text(encoding="utf-8")
    assert "ac-vdwafey-shard-00-00.qlfcuc9.mongodb.net" not in crud_py

    # Deleted obsolete files & broken submodule pointer
    assert not (ROOT / "frontend").exists()
    assert not (ROOT / "scripts" / "verify_m10_ui_quiz.py").exists()
    assert not (ROOT / "scripts" / "verify_challenger2_ui.py").exists()
    assert not (ROOT / "docs" / "runbook.md").exists()
    assert not (ROOT / "docs" / "model-selection-playbook.md").exists()
    assert not (ROOT / "docs" / "token-optimization-guide.md").exists()
    assert not (ROOT / "ml-services" / "tests").exists()
    for legacy in (
        "test_cleaner_stress.py",
        "test_pipeline.py",
        "verify_cleaning.py",
        "verify_evaluator.py",
        "verify_ingestion_acceptance.py",
        "verify_job_predictor.py",
        "verify_pipeline.py",
        "verify_salary_predictor.py",
        "verify_spa.py",
    ):
        assert not (ROOT / legacy).exists(), f"Obsolete root file still exists: {legacy}"

    # Docs sync checks
    assert (ROOT / "docs" / "ARCHITECTURE.md").exists()
    api_ref = (ROOT / "docs" / "API_REFERENCE.md").read_text(encoding="utf-8")
    for route in (
        "/api/auth/login/password",
        "/api/auth/signup/request-otp",
        "/api/auth/signup/verify-otp",
        "/api/auth/ping",
        "server_time",
    ):
        assert route in api_ref

    data_model = (ROOT / "docs" / "DATA_MODEL.md").read_text(encoding="utf-8")
    assert "user_test_state" in data_model
    assert "signup_otp" in data_model
    assert "password_hash" in data_model

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "frontend/" not in readme
    assert ("DISABLE_AUTH_FOR_TESTS" + "=1") not in readme

    report = (ROOT / "docs" / "submission" / "ResuListic_AI_Mini_Project_Report.md").read_text(encoding="utf-8")
    slides = (ROOT / "docs" / "submission" / "ResuListic_PPT_Slide_Deck.md").read_text(encoding="utf-8")
    assert "90-minute" not in report
    assert "90-minute" not in slides
    assert "5 Easy MCQs" not in report
    assert "120-minute" in report
    assert "120-minute" in slides


def test_r5_container_hardening_and_ci():
    """Verify Dockerfile non-root/HEALTHCHECK/proxy-headers, .dockerignore, and CI workflow."""
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "USER appuser" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "/api/health" in dockerfile
    assert "--proxy-headers" in dockerfile

    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert ".env.*" in dockerignore
    assert "*.pem" in dockerignore
    assert "frontend/node_modules/" not in dockerignore

    ci_yml = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "ruff check ." in ci_yml
    assert "pytest tests/unit tests/security" in ci_yml
    assert "en_core_web_md" in ci_yml


def test_r2_main_py_ast_sync_routes_and_schemas():
    """Verify 7 blocking routes are sync def, strict extra='forbid' models, and response_model coverage."""
    src = (ROOT / "main.py").read_text(encoding="utf-8")
    tree = ast.parse(src)

    expected_sync = {
        "parse_resume",
        "get_user_skills",
        "start_test",
        "submit_test",
        "evaluate_submission",
        "predict_domain_endpoint",
        "predict_salary_endpoint",
    }
    found_sync = set()
    api_routes_without_response_model = []

    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in expected_sync:
            found_sync.add(node.name)
        if isinstance(node, ast.AsyncFunctionDef) and node.name in expected_sync:
            raise AssertionError(f"{node.name} must be sync def, not async def")
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    if isinstance(dec.func.value, ast.Name) and dec.func.value.id == "app":
                        if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                            path = dec.args[0].value
                            if path.startswith("/api/"):
                                kw_names = {kw.arg for kw in dec.keywords}
                                if "response_model" not in kw_names:
                                    api_routes_without_response_model.append(path)

    assert found_sync == expected_sync
    assert api_routes_without_response_model == []

    # Verify strict extra="forbid" subclasses in main.py
    for cls_name in (
        "StartTestRequestStrict",
        "AnswerSubmissionStrict",
        "PredictDomainRequestStrict",
        "PredictSalaryRequestStrict",
    ):
        assert cls_name in src
    assert re.search(r"response_model_exclude_none=True", src)
