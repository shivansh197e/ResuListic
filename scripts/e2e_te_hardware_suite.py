#!/usr/bin/env python3
"""
Opaque-Box 4-Tier E2E Test Suite for ResuListic (Teenage Engineering Hardware SPA)
==================================================================================

Derived from:
  - .agents/teamwork/ORIGINAL_REQUEST.md (Follow-up 2026-11-24T17:49:33Z)
  - .agents/teamwork/orchestrator_11/PROJECT.md (Feature Inventory F3-F9, F14 & Contracts)
  - design-system/resulistic/MASTER.md (+ pages/dashboard.md, pages/quiz.md)

Tiers:
  Tier 1 (Feature Coverage): Health telemetry, Stage 1 intake, Stage 2 skills & mode toggle,
      Stage 3 25Q 3-track navigation & live /api/evaluate, Stage 4 4-in-1 modules & review dialog.
  Tier 2 (Boundary & Corner Cases): Invalid/oversized file rejection, empty skills guard,
      Error404View & all 3 recovery buttons, !isStub coding Q21-Q25 initial unanswered state,
      localStorage autosave & reload recovery + expired-timer auto-submit clamp,
      zero horizontal overflow & TE Hardware DOM/Ponytail checks.
  Tier 3 (Cross-Feature Pairwise): Offline/demo fallback full chain (1000ms parse fallback ->
      SESSION_ALPHA_099 -> gradeOffline -> Stage 4 zero-score preservation & unemployed gate),
      Stage 3 mock -> /api/submit-test -> sequential predict-domain -> predict-salary +
      experience_tier switch.
  Tier 4 (Real-World E2E Scenarios): Full 4-stage walkthroughs on Desktop (1440x900) &
      Mobile (375x812) with screenshot capture to static/screenshots/e2e/ and zero
      unexpected console/page errors.

Usage:
  d:\\ResuListic\\venv\\Scripts\\python.exe scripts\\e2e_te_hardware_suite.py
  d:\\ResuListic\\venv\\Scripts\\python.exe scripts\\e2e_te_hardware_suite.py --base-url http://127.0.0.1:8000
  d:\\ResuListic\\venv\\Scripts\\python.exe scripts\\e2e_te_hardware_suite.py --require-atlas
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_SITE = os.path.join(PROJECT_ROOT, "venv", "Lib", "site-packages")
if os.path.exists(VENV_SITE) and VENV_SITE not in sys.path:
    sys.path.insert(0, VENV_SITE)

from playwright.sync_api import Browser, BrowserContext, Page, Route, sync_playwright  # noqa: E402


DEFAULT_PDF_PATH = os.path.join(PROJECT_ROOT, "Complete_System_Architecture.pdf")
INDEX_HTML_PATH = os.path.join(PROJECT_ROOT, "static", "index.html")
DEFAULT_SCREENSHOTS_DIR = os.path.join(PROJECT_ROOT, "static", "screenshots", "e2e")

EXPECTED_CANVAS_RGB = "rgb(236, 234, 228)"     # #ECEAE4
EXPECTED_INK_RGB = "rgb(24, 24, 27)"           # #18181B
EXPECTED_SIGNAL_RGB = "rgb(255, 77, 0)"        # #FF4D00
EMOJI_RE = re.compile(r"[\U00010000-\U0010ffff]|[\u2600-\u27ff]")
ENTITY_EMOJI_RE = re.compile(r"&#(?:x1[0-9a-f]{4}|12[0-9]{4}|13[0-9]{4});", re.IGNORECASE)

VALID_TWO_SUM_CODE = (
    "def solution(nums, target):\n"
    "    seen = {}\n"
    "    for idx, val in enumerate(nums):\n"
    "        diff = target - val\n"
    "        if diff in seen:\n"
    "            return [seen[diff], idx]\n"
    "        seen[val] = idx\n"
    "    return []\n"
)

MOCK_PARSE_RESPONSE = {
    "message": "Resume parsed (deterministic route fallback when Atlas is unreachable).",
    "data": {
        "_id": "e2e_cand_01",
        "profile": {
            "name": "Ada Lovelace",
            "headline": "Systems & Full-Stack Engineer",
        },
        "contact": {
            "emails": ["ada@resulistic.dev"],
            "phones": ["+1-555-0100"],
            "links": ["github.com/ada"],
        },
        "raw_text": "Ada Lovelace. Python, FastAPI, React, Docker, PostgreSQL, Data Structures and Algorithms. B.Tech IIT Delhi.",
        "enrichment": {
            "skills": {
                "high": ["Python", "FastAPI", "React", "DSA"],
                "medium": ["Docker", "PostgreSQL", "System Design"],
            }
        },
    },
}


@dataclass
class CaseResult:
    tier: int
    case_id: str
    title: str
    passed: bool
    duration_ms: float
    details: str = ""


@dataclass
class SuiteContext:
    base_url: str
    require_atlas: bool
    screenshots_dir: str
    pdf_path: str
    atlas_reachable: Optional[bool] = None
    atlas_note: str = ""
    results: List[CaseResult] = field(default_factory=list)


def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_for_health(base_url: str, timeout_s: float = 20.0) -> Dict[str, Any]:
    deadline = time.time() + timeout_s
    last_err: Optional[Exception] = None
    health_url = f"{base_url.rstrip('/')}/api/health"
    while time.time() < deadline:
        try:
            req = urllib.request.Request(health_url, headers={"User-Agent": "ResuListic-E2E/1.0"})
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_err = exc
        time.sleep(0.25)
    raise RuntimeError(f"Server at {health_url} did not become healthy within {timeout_s}s: {last_err}")


def start_uvicorn_server() -> Tuple[subprocess.Popen[str], str, str]:
    port = get_free_port()
    base_url = f"http://127.0.0.1:{port}"
    fd, log_path = tempfile.mkstemp(prefix="resulistic_uvicorn_", suffix=".log")
    os.close(fd)
    log_f = open(log_path, "w", encoding="utf-8", errors="replace")
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--log-level",
        "warning",
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=PROJECT_ROOT,
        stdout=log_f,
        stderr=subprocess.STDOUT,
        text=True,
    )
    log_f.close()
    try:
        wait_for_health(base_url, timeout_s=25.0)
    except Exception:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as rf:
                logs = rf.read()[-2000:]
        except Exception:
            logs = ""
        raise RuntimeError(f"Failed to start uvicorn on {base_url}.\nLOGS:\n{logs}")
    return proc, base_url, log_path


def make_temp_pdf_if_needed() -> Tuple[str, bool]:
    if os.path.exists(DEFAULT_PDF_PATH):
        return DEFAULT_PDF_PATH, False
    fd, tmp_path = tempfile.mkstemp(prefix="resulistic_e2e_", suffix=".pdf")
    os.close(fd)
    minimal_pdf = (
        b"%PDF-1.4\n1 0 obj<<>>endobj\n2 0 obj<< /Length 44 >>stream\n"
        b"BT /F1 12 Tf 72 720 Td (Python FastAPI React) Tj ET\nendstream\nendobj\n"
        b"xref\n0 3\n0000000000 65535 f \ntrailer<< /Root 1 0 R /Size 3 >>\nstartxref\n120\n%%EOF\n"
    )
    with open(tmp_path, "wb") as f:
        f.write(minimal_pdf)
    return tmp_path, True


def is_atlas_tls_or_timeout_error(detail: str) -> bool:
    low = detail.lower()
    markers = (
        "tlsv1_alert_internal_error",
        "serverselectiontimeouterror",
        "autoreconnect",
        "ssl handshake",
        "timed out",
        "no servers found yet",
        "connection closed",
    )
    return any(m in low for m in markers)


def probe_atlas_via_health_or_skills(ctx: SuiteContext) -> None:
    """Quick preflight check when Tier 1 didn't run before Tier 2/3/4."""
    if ctx.atlas_reachable is not None:
        return
    url = f"{ctx.base_url.rstrip('/')}/api/user-skills/__e2e_probe__"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ResuListic-E2E/1.0"})
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            if resp.status in (200, 404):
                ctx.atlas_reachable = True
    except urllib.error.HTTPError as he:
        if he.code == 404:
            ctx.atlas_reachable = True
        else:
            try:
                body = he.read().decode("utf-8", errors="replace")
            except Exception:
                body = he.reason or ""
            ctx.atlas_reachable = False
            ctx.atlas_note = f"HTTP {he.code}: {body[:160]}"
    except Exception as exc:
        ctx.atlas_reachable = False
        ctx.atlas_note = str(exc)[:160]


def install_parse_resume_fallback_route(page: Page, user_id: str) -> None:
    def _handler(route: Route) -> None:
        payload = json.loads(json.dumps(MOCK_PARSE_RESPONSE))
        payload["data"]["_id"] = user_id
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(payload),
        )

    page.route("**/api/parse-resume", _handler)


def install_user_skills_fallback_route(page: Page) -> None:
    def _handler(route: Route) -> None:
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({
                "high_confidence": ["Python", "FastAPI", "React", "DSA"],
                "medium_confidence": ["Docker", "PostgreSQL", "System Design"],
            }),
        )

    page.route("**/api/user-skills/*", _handler)


def upload_and_reach_stage2(page: Page, ctx: SuiteContext, user_id: Optional[str] = None, allow_live_probe: bool = True) -> str:
    """Completes Stage 1 intake and navigates to Stage 2, honoring Atlas mode."""
    uid_input = page.locator("#user-id-input")
    uid_input.wait_for(state="visible", timeout=8000)
    if user_id:
        uid_input.fill(user_id)
    active_uid = uid_input.input_value().strip() or "user_123"

    file_input = page.locator("#resume-file-input")
    file_input.set_input_files(ctx.pdf_path)

    parse_btn = page.locator("#btn-parse-resume")
    page.wait_for_function("() => !document.getElementById('btn-parse-resume')?.disabled", timeout=5000)
    time.sleep(0.18)  # allow 80ms CSS transition to settle

    btn_bg = parse_btn.evaluate("el => getComputedStyle(el).backgroundColor")
    assert btn_bg == EXPECTED_SIGNAL_RGB, f"Expected #btn-parse-resume bg {EXPECTED_SIGNAL_RGB}, got {btn_bg}"

    # If we already know Atlas is unreachable and live probe isn't requested, route Stage 1 upload cleanly
    if not allow_live_probe and ctx.atlas_reachable is False:
        install_parse_resume_fallback_route(page, active_uid)
        parse_btn.click()
        page.locator("h1:has-text('Verified Skill Taxonomy')").wait_for(state="visible", timeout=10000)
        page.unroute("**/api/parse-resume")
        return active_uid

    with page.expect_response(lambda r: "/api/parse-resume" in r.url and r.request.method == "POST", timeout=20000) as resp_info:
        parse_btn.click()
    resp = resp_info.value

    if resp.status == 200:
        ctx.atlas_reachable = True
        page.locator("h1:has-text('Verified Skill Taxonomy')").wait_for(state="visible", timeout=10000)
        return active_uid

    body_text = ""
    try:
        body_text = resp.text()
    except Exception:
        pass

    if ctx.require_atlas:
        raise AssertionError(f"--require-atlas active: /api/parse-resume failed with HTTP {resp.status}: {body_text[:250]}")

    if resp.status >= 500 and is_atlas_tls_or_timeout_error(body_text):
        ctx.atlas_reachable = False
        ctx.atlas_note = f"HTTP {resp.status} on /api/parse-resume: {body_text[:180]}"
        # Verify Stage 1 rendered error banner cleanly without crashing
        page.locator("#upload-error-slot .alrt").wait_for(state="visible", timeout=5000)
        install_parse_resume_fallback_route(page, active_uid)
        parse_btn.click()
        page.locator("h1:has-text('Verified Skill Taxonomy')").wait_for(state="visible", timeout=10000)
        page.unroute("**/api/parse-resume")
        return active_uid

    raise AssertionError(f"Unexpected /api/parse-resume HTTP {resp.status}: {body_text[:250]}")


def assert_no_horizontal_overflow(page: Page, label: str) -> None:
    metrics = page.evaluate(
        "() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth })"
    )
    assert metrics["scrollWidth"] <= metrics["innerWidth"], (
        f"Horizontal overflow at {label}: scrollWidth={metrics['scrollWidth']} > innerWidth={metrics['innerWidth']}"
    )


def new_context(browser: Browser, width: int = 1440, height: int = 900, mobile: bool = False) -> Tuple[BrowserContext, Page, List[str], List[str]]:
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        has_touch=mobile,
        is_mobile=mobile,
        device_scale_factor=1,
    )
    page = ctx.new_page()
    console_errors: List[str] = []
    page_errors: List[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    return ctx, page, console_errors, page_errors


def record_case(ctx: SuiteContext, tier: int, case_id: str, title: str, fn: Callable[[], str]) -> None:
    t0 = time.perf_counter()
    try:
        details = fn() or "OK"
        elapsed = (time.perf_counter() - t0) * 1000.0
        ctx.results.append(CaseResult(tier, case_id, title, True, elapsed, details))
        print(f"  [PASS] {case_id} ({elapsed:.0f}ms) — {title} | {details}", flush=True)
    except Exception as exc:
        elapsed = (time.perf_counter() - t0) * 1000.0
        ctx.results.append(CaseResult(tier, case_id, title, False, elapsed, str(exc)))
        print(f"  [FAIL] {case_id} ({elapsed:.0f}ms) — {title} | {exc}", flush=True)


# =============================================================================
# TIER 1: FEATURE COVERAGE (F3, F4, F5, F6, F8)
# =============================================================================

def run_tier_1(browser: Browser, ctx: SuiteContext) -> None:
    print("\n" + "=" * 84)
    print(" TIER 1: FEATURE COVERAGE (Live Uvicorn + Chromium 1440x900)")
    print("=" * 84)

    bctx, page, console_errors, page_errors = new_context(browser, 1440, 900)
    try:
        # T1.1: Global Hardware Shell & Health Telemetry (F3)
        def t1_1() -> str:
            icon_statuses: List[int] = []
            page.on("response", lambda r: icon_statuses.append(r.status) if "logo-mark.svg" in r.url else None)
            page.goto(ctx.base_url, wait_until="domcontentloaded")
            page.locator("#app-header").wait_for(state="visible", timeout=8000)
            page.locator("#health-led:has-text('ONLINE // FASTAPI')").wait_for(state="visible", timeout=8000)

            assert "ResuListic" in page.title(), f"Unexpected title: {page.title()}"
            assert page.locator("#app-header svg").count() >= 1, "Missing brand SVG in header"
            assert page.locator("#hdr-user-id").inner_text().strip() != "", "Empty header user ID"
            assert page.locator("#app-stepper .step-btn").count() == 4, "Stepper must have 4 stages"
            assert page.locator("#app-stepper .step-btn[aria-current='step']").count() == 1, "Step 1 must be current"
            assert page.locator("button:has-text('Start Over')").is_visible(), "Missing Start Over button"
            assert not icon_statuses or all(s == 200 for s in icon_statuses), f"Icon request non-200: {icon_statuses}"
            return f"ONLINE // FASTAPI verified, 4-stage stepper, icon statuses={icon_statuses or ['cached']}"

        record_case(ctx, 1, "T1.1", "Global hardware shell & /api/health telemetry (F3)", t1_1)

        # T1.2: Stage 1 Intake & Validation (F4)
        def t1_2() -> str:
            uid_before = page.locator("#hdr-user-id").inner_text().strip()
            page.locator("button:has-text('New ID')").click()
            uid_after = page.locator("#hdr-user-id").inner_text().strip()
            assert uid_after != uid_before, "New ID button did not rotate user ID"
            assert page.locator("#btn-parse-resume").is_disabled(), "Parse button must start disabled without file"

            used_uid = upload_and_reach_stage2(page, ctx, user_id=uid_after, allow_live_probe=True)
            atlas_lbl = "live Atlas DB" if ctx.atlas_reachable else "Atlas unreachable -> route fallback after real 500 check"
            return f"uid={used_uid} reached Stage 2 ({atlas_lbl})"

        record_case(ctx, 1, "T1.2", "Stage 1 resume intake, New ID & upload progression (F4)", t1_2)

        # T1.3: Stage 2 Skill Selection & live/mock Mode Toggle (F5)
        def t1_3() -> str:
            page.locator("h1:has-text('Verified Skill Taxonomy')").wait_for(state="visible", timeout=8000)
            initial_cnt = int(page.locator("#skill-selected-count").inner_text().strip())
            assert initial_cnt > 0, f"Expected initial selected skills > 0, got {initial_cnt}"

            page.locator("#skill-search").fill("Python")
            visible_skills = page.locator("#skill-lists-container button.sk-key").count()
            assert visible_skills >= 1, "Search for 'Python' returned 0 matches"
            page.locator("#skill-search").fill("")

            page.locator("button:has-text('Clear')").click()
            assert page.locator("#skill-selected-count").inner_text().strip() == "0", "Clear must set selected count to 0"
            assert page.locator("#btn-proceed-test").is_disabled(), "Proceed button must disable when 0 skills selected"

            page.locator("button:has-text('Select All')").click()
            restored_cnt = int(page.locator("#skill-selected-count").inner_text().strip())
            assert restored_cnt == initial_cnt, f"Select All count {restored_cnt} != {initial_cnt}"

            # Toggle custom skill addition
            page.locator("#custom-skill").fill("GraphQL")
            page.locator("#btn-add-skill").click()
            after_add = int(page.locator("#skill-selected-count").inner_text().strip())
            assert after_add >= restored_cnt, "Adding custom skill did not keep/increment count"

            # Mode radiogroup check: default live -> switch to mock
            live_btn = page.locator("button.mode-btn[data-mode='live']")
            mock_btn = page.locator("button.mode-btn[data-mode='mock']")
            assert live_btn.get_attribute("aria-checked") == "true", "Default mode should be live"
            mock_btn.click()
            assert mock_btn.get_attribute("aria-checked") == "true", "Mock mode toggle failed"
            assert live_btn.get_attribute("aria-checked") == "false", "Live mode should uncheck"
            return f"skills={after_add}, search/clear/selectAll/custom-add & live->mock toggle verified"

        record_case(ctx, 1, "T1.3", "Stage 2 skill selection, search, custom add & mode toggle (F5)", t1_3)

        # T1.4: Stage 3 25Q Navigation (3 Tracks) & Coding Judge /api/evaluate (F6)
        def t1_4() -> str:
            with page.expect_response(lambda r: "/api/start-test" in r.url and r.request.method == "POST", timeout=20000) as st_resp:
                page.locator("#btn-proceed-test").click()
            assert st_resp.value.status == 200, f"/api/start-test returned {st_resp.value.status}"

            page.locator("#hud-q-counter:has-text('Question 1 of 25')").wait_for(state="visible", timeout=10000)
            timer_txt = page.locator("#timer-readout").inner_text().strip()
            assert timer_txt.startswith("Time Remaining:"), f"Unexpected timer readout: {timer_txt}"

            # Verify 3 tracks in desktop sidebar (.q-side)
            assert page.locator(".q-side:has-text('Track 1: Screening MCQs')").is_visible(), "Track 1 missing"
            assert page.locator(".q-side:has-text('Track 2: Moderate Coding')").is_visible(), "Track 2 missing"
            assert page.locator(".q-side:has-text('Track 3: Hard Algo & System')").is_visible(), "Track 3 missing"
            assert page.locator(".q-side button.q-btn[data-qidx]").count() == 25, "Expected 25 palette keys"

            # Answer Q1 and test Next / Previous navigation
            q1_opt_a = page.locator(".mcq-o[data-opt='A']")
            q1_opt_a.click()
            assert q1_opt_a.get_attribute("aria-checked") == "true", "MCQ option A not marked checked"

            page.locator("button:has-text('Next Question')").click()
            page.locator("#hud-q-counter:has-text('Question 2 of 25')").wait_for(state="visible", timeout=5000)
            page.locator("button:has-text('Previous Question')").click()
            page.locator("#hud-q-counter:has-text('Question 1 of 25')").wait_for(state="visible", timeout=5000)
            assert page.locator(".mcq-o[data-opt='A']").get_attribute("aria-checked") == "true", "Q1 answer not preserved"

            # Jump to Q21 (index 20 - Moderate Coding) and verify Tab + live /api/evaluate
            page.locator(".q-side button.q-btn[data-qidx='20']").click()
            page.locator("#hud-q-counter:has-text('Question 21 of 25')").wait_for(state="visible", timeout=5000)
            editor = page.locator("#code-editor")
            editor.click()
            editor.press("Tab")
            assert "    " in editor.input_value(), "Tab key did not insert 4 spaces"
            editor.fill(VALID_TWO_SUM_CODE)

            with page.expect_response(lambda r: "/api/evaluate" in r.url and r.request.method == "POST", timeout=20000) as ev_resp:
                page.locator("#btn-run-judge").click()
            assert ev_resp.value.status == 200, f"/api/evaluate returned {ev_resp.value.status}"
            eval_json = ev_resp.value.json()
            assert "score" in eval_json and "feedback" in eval_json, f"Malformed evaluate response: {eval_json}"
            page.locator("#eval-result-slot:has-text('Score:')").wait_for(state="visible", timeout=5000)

            # Jump to Track 3 Hard Q25 (index 24)
            page.locator(".q-side button.q-btn[data-qidx='24']").click()
            page.locator("#hud-q-counter:has-text('Question 25 of 25')").wait_for(state="visible", timeout=5000)
            trk_lbl = (page.locator("#hud-track-label").text_content() or "").strip()
            assert "50M Track" in trk_lbl, f"Expected '50M Track' in #hud-track-label, got '{trk_lbl}'"
            assert page.locator("button:has-text('Submit Assessment')").is_visible(), "Submit Assessment button not visible on Q25"
            return f"25Q 3 tracks verified, /api/evaluate score={eval_json['score']}"

        record_case(ctx, 1, "T1.4", "Stage 3 25Q 3-track navigation & live /api/evaluate (F6)", t1_4)

        # T1.5: Stage 4 4-in-1 Console Modules & Review Dialog (F8)
        def t1_5() -> str:
            with page.expect_response(lambda r: "/api/submit-test" in r.url and r.request.method == "POST", timeout=20000) as sub_resp:
                page.locator("button:has-text('Submit Assessment')").click()
            assert sub_resp.value.status == 200, f"/api/submit-test returned {sub_resp.value.status}"

            page.locator("h1:has-text('Assessment Audit & Valuation')").wait_for(state="visible", timeout=10000)
            assert page.locator("#te-score-gauge").is_visible(), "Missing #te-score-gauge"
            assert page.locator("#te-radar-svg").is_visible(), "Missing #te-radar-svg"
            assert page.locator("#stage4-panel:has-text('100-Mark Scoreboard')").is_visible()

            # Test review filter tabs & modal dialog
            page.locator("button[data-filter='coding']").first.click()
            assert page.locator("#review-list .crd").count() == 5, "CODING filter should show 5 coding items"
            page.locator("button[data-filter='mcq']").first.click()
            assert page.locator("#review-list .crd").count() == 20, "MCQ filter should show 20 items"
            page.locator("button[data-filter='all']").first.click()

            page.locator("button:has-text('View Detailed Answer Explanations')").click()
            page.locator("dialog#review-dialog[open]").wait_for(state="visible", timeout=5000)
            assert page.locator("#review-dialog-list .crd").count() == 25, "Review dialog should show 25 items"
            page.locator("dialog#review-dialog footer button:has-text('Close')").click()
            assert page.locator("dialog#review-dialog[open]").count() == 0, "Review dialog did not close"

            # Switch to Domain, Career, Salary modules (allow up to 25s for sequential ML + Atlas fallback)
            page.locator("button.m-tab[data-mod='domain']").click()
            page.locator("#stage4-panel:has-text('Domain Probabilities')").wait_for(state="visible", timeout=25000)
            page.locator("button.m-tab[data-mod='career']").click()
            page.locator("#stage4-panel:has-text('Career Switch Pathways')").wait_for(state="visible", timeout=25000)
            page.locator("button.m-tab[data-mod='salary']").click()
            page.locator("#stage4-panel:has-text('Predicted Compensation')").wait_for(state="visible", timeout=25000)
            assert page.locator("#exp-tier-select").is_visible(), "Missing #exp-tier-select"

            assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
            # Note: if Atlas was unreachable in T1.2, that single intentional probe produced one HTTP 500 console error.
            if ctx.atlas_reachable:
                assert len(console_errors) == 0, f"Console errors: {console_errors}"
            return "4-in-1 modules (performance/domain/career/salary), filters & review dialog verified"

        record_case(ctx, 1, "T1.5", "Stage 4 4-in-1 modules & answer review dialog (F8)", t1_5)
    finally:
        bctx.close()


# =============================================================================
# TIER 2: BOUNDARY & CORNER CASES (F4, F5, F6, F7, F9)
# =============================================================================

def run_tier_2(browser: Browser, ctx: SuiteContext) -> None:
    print("\n" + "=" * 84)
    print(" TIER 2: BOUNDARY & CORNER CASES (Errors, Recovery, !isStub, LocalStorage, TE Purity)")
    print("=" * 84)
    probe_atlas_via_health_or_skills(ctx)

    # T2.1: Invalid & Oversized File Rejection (F4)
    bctx, page, _, _ = new_context(browser, 1440, 900)
    try:
        def t2_1() -> str:
            page.goto(ctx.base_url, wait_until="domcontentloaded")
            page.locator("#resume-file-input").set_input_files({
                "name": "invalid_payload.txt",
                "mimeType": "text/plain",
                "buffer": b"not a resume",
            })
            err_slot = page.locator("#upload-error-slot .alrt")
            err_slot.wait_for(state="visible", timeout=3000)
            assert "Unsupported format" in err_slot.inner_text(), f"Unexpected invalid file error: {err_slot.inner_text()}"
            assert page.locator("#btn-parse-resume").is_disabled(), "Parse button must stay disabled on invalid extension"

            # Synthetic >10 MB File via DataTransfer + change event (no large disk file needed)
            page.evaluate(
                """() => {
                    const input = document.getElementById('resume-file-input');
                    const dt = new DataTransfer();
                    const bigBuf = new Uint8Array(10 * 1024 * 1024 + 2048);
                    dt.items.add(new File([bigBuf], 'oversized_resume.pdf', { type: 'application/pdf' }));
                    input.files = dt.files;
                    input.dispatchEvent(new Event('change', { bubbles: true }));
                }"""
            )
            err_slot.wait_for(state="visible", timeout=3000)
            assert "10MB" in err_slot.inner_text(), f"Unexpected oversized error: {err_slot.inner_text()}"
            assert page.locator("#btn-parse-resume").is_disabled(), "Parse button must stay disabled on >10MB file"
            return "Rejected .txt and >10MB .pdf cleanly"

        record_case(ctx, 2, "T2.1", "Invalid extension & >10MB oversized file rejection (F4)", t2_1)
    finally:
        bctx.close()

    # T2.2 & T2.3: Empty Skills Guard (F5) + Error404View & All 3 Recovery Buttons (F7)
    bctx, page, _, page_errors = new_context(browser, 1440, 900)
    try:
        def t2_2() -> str:
            page.goto(ctx.base_url, wait_until="domcontentloaded")
            upload_and_reach_stage2(page, ctx, user_id="e2e_t2_user", allow_live_probe=False)
            page.locator("button:has-text('Clear')").click()
            assert page.locator("#skill-selected-count").inner_text().strip() == "0"
            assert page.locator("#btn-proceed-test").is_disabled(), "Proceed must be disabled when 0 skills selected"
            page.locator("#custom-skill").fill("   ")
            page.locator("#btn-add-skill").click()
            assert page.locator("#skill-selected-count").inner_text().strip() == "0", "Whitespace skill should be ignored"
            page.locator("button:has-text('Select All')").click()
            assert int(page.locator("#skill-selected-count").inner_text().strip()) > 0
            return "0-skills disabled guard & blank custom skill rejection verified"

        record_case(ctx, 2, "T2.2", "Empty skills disabled guard & blank custom skill rejection (F5)", t2_2)

        def t2_3() -> str:
            page.locator("button.mode-btn[data-mode='mock']").click()
            # Force HTTP 404 on /api/start-test
            page.route(
                "**/api/start-test",
                lambda r: r.fulfill(
                    status=404,
                    content_type="application/json",
                    body=json.dumps({"detail": "Synthetic 404: session generation failed"}),
                ),
            )
            page.locator("#btn-proceed-test").click()
            err_view = page.locator("#error-recovery-view")
            err_view.wait_for(state="visible", timeout=8000)

            txt = err_view.inner_text()
            for expected in ("404", "Test Generation Failed / Session Not Found", "Diagnostic Metadata", "Synthetic 404"):
                assert expected in txt, f"Missing '{expected}' in Error404View"

            bg = err_view.evaluate("el => getComputedStyle(el).backgroundColor")
            assert bg == EXPECTED_INK_RGB, f"Expected #error-recovery-view bg {EXPECTED_INK_RGB}, got {bg}"

            retry_btn = err_view.locator("button:has-text('Retry Test Generation')")
            alt_btn = err_view.locator("button:has-text('Select Alternate Skills')")
            upload_btn = err_view.locator("button:has-text('Upload New Resume')")
            assert retry_btn.is_visible() and alt_btn.is_visible() and upload_btn.is_visible()
            retry_bg = retry_btn.evaluate("el => getComputedStyle(el).backgroundColor")
            assert retry_bg == EXPECTED_SIGNAL_RGB, f"Expected Retry button bg {EXPECTED_SIGNAL_RGB}, got {retry_bg}"

            # 1) Retry Test Generation after clearing 404 route -> succeeds into Stage 3
            page.unroute("**/api/start-test")
            retry_btn.click()
            page.locator("#hud-q-counter:has-text('Question 1 of 25')").wait_for(state="visible", timeout=20000)

            # Re-trigger 404 from Stage 2 -> test Select Alternate Skills
            page.locator("#app-stepper button.step-btn:has-text('Verified Skills')").click()
            page.locator("h1:has-text('Verified Skill Taxonomy')").wait_for(state="visible", timeout=5000)
            page.route(
                "**/api/start-test",
                lambda r: r.fulfill(status=404, content_type="application/json", body=json.dumps({"detail": "Fault 2"})),
            )
            page.locator("#btn-proceed-test").click()
            err_view.wait_for(state="visible", timeout=8000)
            alt_btn.click()
            page.locator("h1:has-text('Verified Skill Taxonomy')").wait_for(state="visible", timeout=5000)

            # Re-trigger 404 -> test Upload New Resume
            page.locator("#btn-proceed-test").click()
            err_view.wait_for(state="visible", timeout=8000)
            upload_btn.click()
            page.locator("h1:has-text('Resume Intake & Parsing')").wait_for(state="visible", timeout=5000)
            page.unroute("**/api/start-test")
            assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
            return "All 3 recovery triggers (Retry, Select Alternate Skills, Upload New Resume) verified"

        record_case(ctx, 2, "T2.3", "Error404View diagnostics & all 3 recovery buttons (F7)", t2_3)
    finally:
        bctx.close()

    # T2.4 & T2.5: !isStub initial unanswered Q21-Q25 + localStorage reload & expired-timer auto-submit (F6)
    bctx, page, _, page_errors = new_context(browser, 1440, 900)
    try:
        def t2_4() -> str:
            page.goto(ctx.base_url, wait_until="domcontentloaded")
            upload_and_reach_stage2(page, ctx, user_id="e2e_t2_stub", allow_live_probe=False)
            page.locator("button.mode-btn[data-mode='mock']").click()
            page.locator("#btn-proceed-test").click()
            page.locator("#hud-q-counter:has-text('Question 1 of 25')").wait_for(state="visible", timeout=20000)

            # Initially Q21-Q25 (qidx 20..24) must NOT be marked .done (starter stub only)
            for qidx in range(20, 25):
                cls = page.locator(f".q-side button.q-btn[data-qidx='{qidx}']").get_attribute("class") or ""
                assert "done" not in cls.split(), f"Q{qidx + 1} incorrectly marked answered initially (class='{cls}')"

            # Navigate to Q21, verify starter code is treated as unanswered, write real code, verify answered
            page.locator(".q-side button.q-btn[data-qidx='20']").click()
            starter = page.locator("#code-editor").input_value()
            page.locator("#code-editor").fill(VALID_TWO_SUM_CODE)
            page.locator(".q-side button.q-btn[data-qidx='0']").click()  # move away so Q21 shows done state
            q21_cls = page.locator(".q-side button.q-btn[data-qidx='20']").get_attribute("class") or ""
            assert "done" in q21_cls.split(), f"Q21 with valid code not marked done (class='{q21_cls}')"

            # Restore starter code -> must revert to unanswered
            page.locator(".q-side button.q-btn[data-qidx='20']").click()
            page.locator("#code-editor").fill(starter)
            page.locator(".q-side button.q-btn[data-qidx='0']").click()
            q21_cls_after = page.locator(".q-side button.q-btn[data-qidx='20']").get_attribute("class") or ""
            assert "done" not in q21_cls_after.split(), "Q21 did not revert to unanswered when restored to starter stub"
            return "Q21-Q25 !isStub initial unanswered & stub-revert verified"

        record_case(ctx, 2, "T2.4", "!isStub coding Q21-Q25 initial unanswered state (F6)", t2_4)

        def t2_5() -> str:
            # Answer Q1='B' and write code in Q21, wait for 150ms debounced saveAssessment()
            page.locator(".mcq-o[data-opt='B']").click()
            page.locator(".q-side button.q-btn[data-qidx='20']").click()
            page.locator("#code-editor").fill(VALID_TWO_SUM_CODE)
            time.sleep(0.35)

            ls_snapshot = page.evaluate(
                """() => {
                    const sid = localStorage.getItem('resulistic_active_session');
                    const raw = sid ? localStorage.getItem('resulistic_assessment_state_' + sid) : null;
                    return { sid, raw: raw ? JSON.parse(raw) : null };
                }"""
            )
            assert ls_snapshot["sid"], "Missing resulistic_active_session in localStorage"
            assert ls_snapshot["raw"], "Missing resulistic_assessment_state_<sid> in localStorage"
            assert ls_snapshot["raw"]["answers"].get("0") == "B", "Q1 answer missing from localStorage"
            assert ls_snapshot["raw"]["currentIndex"] == 20, "currentIndex=20 missing from localStorage"

            # Reload and verify full Stage 3 recovery at Q21
            page.reload(wait_until="domcontentloaded")
            page.locator("#hud-q-counter:has-text('Question 21 of 25')").wait_for(state="visible", timeout=10000)
            assert "def solution(nums, target):" in page.locator("#code-editor").input_value(), "Code draft lost on reload"
            q1_cls = page.locator(".q-side button.q-btn[data-qidx='0']").get_attribute("class") or ""
            assert "done" in q1_cls.split(), "Q1 answered state lost on reload"

            # Expired-timer auto-submit clamp: set expires_at to 60s in the past and reload
            page.evaluate(
                """() => {
                    const sid = localStorage.getItem('resulistic_active_session');
                    const key = 'resulistic_assessment_state_' + sid;
                    const data = JSON.parse(localStorage.getItem(key));
                    data.session.expires_at = new Date(Date.now() - 60000).toISOString();
                    localStorage.setItem(key, JSON.stringify(data));
                }"""
            )
            t_reload = time.perf_counter()
            with page.expect_response(lambda r: "/api/submit-test" in r.url and r.request.method == "POST", timeout=20000) as exp_sub:
                page.reload(wait_until="domcontentloaded")
            reload_submit_ms = (time.perf_counter() - t_reload) * 1000.0
            assert exp_sub.value.status == 200, f"Expired auto-submit failed: {exp_sub.value.status}"
            sub_data = exp_sub.value.json()
            assert sub_data.get("status") in ("submitted", "submitted_expired"), f"Unexpected status: {sub_data}"
            page.locator("h1:has-text('Assessment Audit & Valuation')").wait_for(state="visible", timeout=15000)

            # Verify localStorage purged after submit
            remaining = page.evaluate(
                """(sid) => ({
                    active: localStorage.getItem('resulistic_active_session'),
                    state: localStorage.getItem('resulistic_assessment_state_' + sid)
                })""",
                ls_snapshot["sid"],
            )
            assert remaining["active"] is None and remaining["state"] is None, f"localStorage not purged: {remaining}"
            assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
            return f"Reload recovery + expired-timer immediate auto-submit ({reload_submit_ms:.0f}ms, {sub_data.get('status')}) + purge verified"

        record_case(ctx, 2, "T2.5", "localStorage reload recovery & expired-timer auto-submit clamp (F6)", t2_5)
    finally:
        bctx.close()

    # T2.6: Zero Horizontal Overflow (1440x900 & 375x812) & TE Hardware DOM / Ponytail Purity (F9)
    bctx, page, _, _ = new_context(browser, 1440, 900)
    try:
        def t2_6() -> str:
            with open(INDEX_HTML_PATH, "rb") as f:
                raw_bytes = f.read()
            html_text = raw_bytes.decode("utf-8")
            line_count = len(html_text.splitlines())
            byte_count = len(raw_bytes)
            assert line_count < 1600, f"static/index.html lines {line_count} >= 1600"
            assert byte_count < 85000, f"static/index.html bytes {byte_count} >= 85000 (Ponytail budget)"

            for banned in ("@babel/standalone", "babel.min.js", "react-dom", "react.production", "cdn.tailwindcss.com", "axios.min.js", "rounded-full"):
                assert banned.lower() not in html_text.lower(), f"Banned token '{banned}' found in static/index.html"
            assert not EMOJI_RE.search(html_text) and not ENTITY_EMOJI_RE.search(html_text), "Emoji found in static/index.html"

            page.goto(ctx.base_url, wait_until="domcontentloaded")
            assert_no_horizontal_overflow(page, "Stage 1 Desktop 1440x900")
            dom_audit = page.evaluate(
                """() => {
                    const bodyCs = getComputedStyle(document.body);
                    const roundedFull = document.querySelectorAll('.rounded-full').length;
                    const badRadii = [];
                    document.querySelectorAll('button').forEach(b => {
                        const cs = getComputedStyle(b);
                        const r = Math.max(
                            parseFloat(cs.borderTopLeftRadius) || 0,
                            parseFloat(cs.borderTopRightRadius) || 0,
                            parseFloat(cs.borderBottomLeftRadius) || 0,
                            parseFloat(cs.borderBottomRightRadius) || 0
                        );
                        if (r > 4.5) badRadii.push({ text: b.innerText.trim(), r });
                    });
                    const gradMatches = [];
                    document.querySelectorAll('*').forEach(el => {
                        const bgImg = getComputedStyle(el).backgroundImage;
                        if (bgImg && bgImg !== 'none' && /gradient/i.test(bgImg)) gradMatches.push(el.tagName);
                    });
                    const scripts = Array.from(document.scripts).map(s => s.src || '').filter(Boolean);
                    return {
                        bodyBg: bodyCs.backgroundColor,
                        bodyFg: bodyCs.color,
                        roundedFull,
                        badRadii,
                        gradMatches,
                        scripts,
                        innerText: document.body.innerText
                    };
                }"""
            )
            assert dom_audit["bodyBg"] == EXPECTED_CANVAS_RGB, f"Body bg {dom_audit['bodyBg']} != {EXPECTED_CANVAS_RGB}"
            assert dom_audit["bodyFg"] == EXPECTED_INK_RGB, f"Body fg {dom_audit['bodyFg']} != {EXPECTED_INK_RGB}"
            assert dom_audit["roundedFull"] == 0, f"Found .rounded-full elements: {dom_audit['roundedFull']}"
            assert not dom_audit["badRadii"], f"Buttons with radius > 4px: {dom_audit['badRadii']}"
            assert not dom_audit["gradMatches"], f"Gradients found in DOM: {dom_audit['gradMatches']}"
            assert not EMOJI_RE.search(dom_audit["innerText"]), "Raw emoji found in visible DOM"

            page.set_viewport_size({"width": 375, "height": 812})
            assert_no_horizontal_overflow(page, "Stage 1 Mobile 375x812")
            return f"{line_count} lines, {byte_count} bytes, TE tokens & 0 overflow at 1440x900/375x812"

        record_case(ctx, 2, "T2.6", "TE Hardware DOM purity, Ponytail size budget & 0 overflow (F9)", t2_6)
    finally:
        bctx.close()


# =============================================================================
# TIER 3: CROSS-FEATURE PAIRWISE INTERACTIONS (F3-F8)
# =============================================================================

def run_tier_3(browser: Browser, ctx: SuiteContext) -> None:
    print("\n" + "=" * 84)
    print(" TIER 3: CROSS-FEATURE PAIRWISE INTERACTIONS (Offline Chain & Sequential Stage 4)")
    print("=" * 84)
    probe_atlas_via_health_or_skills(ctx)

    # T3.1: Offline/Demo Fallback Full Chain (1000ms parse fallback -> SESSION_ALPHA_099 -> gradeOffline -> 0-score preservation)
    bctx, page, _, page_errors = new_context(browser, 1440, 900)
    try:
        def t3_1() -> str:
            # Abort all /api/* network calls to force true offline fallback path
            page.route("**/api/**", lambda r: r.abort("failed"))
            page.goto(ctx.base_url, wait_until="domcontentloaded")
            page.locator("#health-led:has-text('DEMO // OFFLINE')").wait_for(state="visible", timeout=8000)
            page.locator(".demo-bar:has-text('DEMO FALLBACK:')").wait_for(state="visible", timeout=5000)

            page.locator("#resume-file-input").set_input_files(ctx.pdf_path)
            page.wait_for_function("() => !document.getElementById('btn-parse-resume')?.disabled", timeout=5000)

            t_click = time.perf_counter()
            page.locator("#btn-parse-resume").click()
            page.locator("h1:has-text('Verified Skill Taxonomy')").wait_for(state="visible", timeout=8000)
            fallback_ms = (time.perf_counter() - t_click) * 1000.0
            assert fallback_ms >= 900.0, f"Offline parse fallback fired too fast ({fallback_ms:.0f}ms < 1000ms contract)"
            assert page.locator("#stage-mount:has-text('Demo Candidate')").is_visible(), "Expected Demo Candidate profile tag"

            page.locator("#btn-proceed-test").click()
            page.locator("#hud-q-counter:has-text('Question 1 of 25')").wait_for(state="visible", timeout=8000)
            assert page.locator(".hud:has-text('SESSION_ALPHA_099')").is_visible(), "Expected SESSION_ALPHA_099"
            assert "Which hook is used to manage state" in page.locator("#question-pane").inner_text()

            # Submit with 0 answered questions -> verify gradeOffline preserves 0% / 0/100 (NO || 94 coercion!)
            page.locator(".q-side button.q-btn[data-qidx='24']").click()
            page.locator("button:has-text('Submit Assessment')").click()
            page.locator("h1:has-text('Assessment Audit & Valuation')").wait_for(state="visible", timeout=8000)
            s4_txt = page.locator("#stage4-panel").inner_text()
            assert "0%" in s4_txt and "0 / 25" in s4_txt, f"Expected authentic 0 score preserved, got:\n{s4_txt[:300]}"

            # Check Compensation Intelligence unemployment gate (< 3.0 LPA)
            page.locator("button.m-tab[data-mod='salary']").click()
            page.locator("#stage4-panel:has-text('Unemployed')").wait_for(state="visible", timeout=5000)
            assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
            return f"1000ms fallback ({fallback_ms:.0f}ms) -> SESSION_ALPHA_099 -> 0% score & Unemployed gate preserved"

        record_case(ctx, 3, "T3.1", "Offline/demo fallback chain & 0-score preservation (F4+F6+F8)", t3_1)
    finally:
        bctx.close()

    # T3.2: Stage 3 mock -> /api/submit-test -> sequential predict-domain -> predict-salary + experience_tier switch
    bctx, page, _, page_errors = new_context(browser, 1440, 900)
    try:
        def t3_2() -> str:
            timeline: List[Tuple[str, str, float]] = []

            def on_req(req) -> None:
                for ep in ("/api/submit-test", "/api/predict-domain", "/api/predict-salary"):
                    if ep in req.url and req.method == "POST":
                        timeline.append(("REQ", ep, time.perf_counter()))

            def on_res(res) -> None:
                for ep in ("/api/submit-test", "/api/predict-domain", "/api/predict-salary"):
                    if ep in res.url and res.request.method == "POST":
                        timeline.append(("RES", ep, time.perf_counter()))

            page.on("request", on_req)
            page.on("response", on_res)

            page.goto(ctx.base_url, wait_until="domcontentloaded")
            upload_and_reach_stage2(page, ctx, user_id="e2e_t3_seq", allow_live_probe=False)
            page.locator("button.mode-btn[data-mode='mock']").click()
            page.locator("#btn-proceed-test").click()
            page.locator("#hud-q-counter:has-text('Question 1 of 25')").wait_for(state="visible", timeout=20000)

            # Answer Q1 & Q21 so score is > 0
            page.locator(".mcq-o[data-opt='A']").click()
            page.locator(".q-side button.q-btn[data-qidx='20']").click()
            page.locator("#code-editor").fill(VALID_TWO_SUM_CODE)
            page.locator(".q-side button.q-btn[data-qidx='24']").click()

            with page.expect_response(lambda r: "/api/predict-salary" in r.url and r.request.method == "POST", timeout=20000) as sal_init_info:
                page.locator("button:has-text('Submit Assessment')").click()
            sal_init = sal_init_info.value.json()
            page.locator("h1:has-text('Assessment Audit & Valuation')").wait_for(state="visible", timeout=10000)

            # Verify strict sequential ordering: RES(/api/submit-test) <= REQ(/api/predict-domain) < RES(/api/predict-domain) <= REQ(/api/predict-salary)
            idx_map = {(kind, ep): i for i, (kind, ep, _) in enumerate(timeline)}
            assert ("RES", "/api/submit-test") in idx_map, f"Missing submit-test response in {timeline}"
            assert ("REQ", "/api/predict-domain") in idx_map, f"Missing predict-domain request in {timeline}"
            assert ("RES", "/api/predict-domain") in idx_map, f"Missing predict-domain response in {timeline}"
            assert ("REQ", "/api/predict-salary") in idx_map, f"Missing predict-salary request in {timeline}"
            assert idx_map[("RES", "/api/submit-test")] < idx_map[("REQ", "/api/predict-domain")], f"predict-domain fired before submit-test finished: {timeline}"
            assert idx_map[("RES", "/api/predict-domain")] < idx_map[("REQ", "/api/predict-salary")], f"predict-salary was NOT sequential after predict-domain: {timeline}"

            # Switch to salary module and toggle experience_tier fresher -> senior
            page.locator("button.m-tab[data-mod='salary']").click()
            page.locator("#exp-tier-select").wait_for(state="visible", timeout=8000)
            fresher_lpa = float(sal_init.get("predicted_lpa", 0))

            with page.expect_response(lambda r: "/api/predict-salary" in r.url and r.request.method == "POST", timeout=15000) as sal_sr_info:
                page.locator("#exp-tier-select").select_option("senior")
            assert sal_sr_info.value.status == 200
            req_payload = json.loads(sal_sr_info.value.request.post_data or "{}")
            assert req_payload.get("experience_tier") == "senior", f"Expected experience_tier=senior, got {req_payload}"
            senior_lpa = float(sal_sr_info.value.json().get("predicted_lpa", 0))
            assert senior_lpa >= fresher_lpa, f"Expected senior LPA ({senior_lpa}) >= fresher LPA ({fresher_lpa})"
            assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
            return f"Sequential chain verified; fresher={fresher_lpa} LPA -> senior={senior_lpa} LPA"

        record_case(ctx, 3, "T3.2", "Sequential submit -> predict-domain -> predict-salary + tier switch (F6+F8)", t3_2)
    finally:
        bctx.close()


# =============================================================================
# TIER 4: REAL-WORLD END-TO-END SCENARIOS (Desktop 1440x900 & Mobile 375x812)
# =============================================================================

def wait_for_ui_settle(page: Page) -> None:
    page.evaluate(
        "() => Promise.all(document.getAnimations().map(a => a.finished.catch(() => {})))"
    )
    page.wait_for_timeout(150)


def run_walkthrough(browser: Browser, ctx: SuiteContext, viewport_name: str, width: int, height: int, mobile: bool) -> str:
    os.makedirs(ctx.screenshots_dir, exist_ok=True)
    bctx, page, console_errors, page_errors = new_context(browser, width, height, mobile=mobile)
    saved_paths: List[str] = []
    try:
        page.goto(ctx.base_url, wait_until="domcontentloaded")
        page.locator("#health-led:has-text('ONLINE // FASTAPI')").wait_for(state="visible", timeout=10000)
        assert_no_horizontal_overflow(page, f"{viewport_name} Stage 1")

        # 1. Stage 1 screenshot
        wait_for_ui_settle(page)
        p1 = os.path.join(ctx.screenshots_dir, f"{viewport_name}_01_stage1_intake.png")
        page.screenshot(path=p1, full_page=True)
        saved_paths.append(p1)

        # Upload & reach Stage 2 (if Atlas known unreachable, use route continuation so console_errors stays 0)
        upload_and_reach_stage2(page, ctx, user_id=f"e2e_{viewport_name}", allow_live_probe=False)
        assert_no_horizontal_overflow(page, f"{viewport_name} Stage 2")

        # 2. Stage 2 screenshot
        wait_for_ui_settle(page)
        p2 = os.path.join(ctx.screenshots_dir, f"{viewport_name}_02_stage2_skills.png")
        page.screenshot(path=p2, full_page=True)
        saved_paths.append(p2)

        # 3. Stage 3 Quiz (mock mode)
        page.locator("button.mode-btn[data-mode='mock']").click()
        page.locator("#btn-proceed-test").click()
        page.locator("#hud-q-counter:has-text('Question 1 of 25')").wait_for(state="visible", timeout=20000)
        assert_no_horizontal_overflow(page, f"{viewport_name} Stage 3")

        if mobile:
            assert page.locator("#mobile-scrubber").is_visible(), "Mobile scrubber must be visible at 375x812"
            assert not page.locator("aside.q-side").is_visible(), "Desktop sidebar must be hidden at 375x812"
            box = page.locator("#mobile-scrubber button.q-btn[data-qidx='0']").bounding_box()
            assert box and box["height"] >= 44, f"Mobile scrubber key height < 44px: {box}"

        # Answer Q1 & evaluate Q21
        page.locator(".mcq-o[data-opt='A']").click()
        if mobile:
            page.locator("#mobile-scrubber button.q-btn[data-qidx='20']").click()
        else:
            page.locator(".q-side button.q-btn[data-qidx='20']").click()
        page.locator("#hud-q-counter:has-text('Question 21 of 25')").wait_for(state="visible", timeout=5000)
        page.locator("#code-editor").fill(VALID_TWO_SUM_CODE)
        with page.expect_response(lambda r: "/api/evaluate" in r.url and r.request.method == "POST", timeout=20000):
            page.locator("#btn-run-judge").click()
        page.locator("#eval-result-slot:has-text('Score:')").wait_for(state="visible", timeout=5000)

        wait_for_ui_settle(page)
        p3 = os.path.join(ctx.screenshots_dir, f"{viewport_name}_03_stage3_quiz.png")
        page.screenshot(path=p3, full_page=True)
        saved_paths.append(p3)

        # Jump to Q25 and submit
        if mobile:
            page.locator("#mobile-scrubber button.q-btn[data-qidx='24']").click()
        else:
            page.locator(".q-side button.q-btn[data-qidx='24']").click()
        with page.expect_response(lambda r: "/api/predict-salary" in r.url and r.request.method == "POST", timeout=20000):
            page.locator("button:has-text('Submit Assessment')").click()

        # 4. Stage 4 Career Intelligence Console
        page.locator("h1:has-text('Assessment Audit & Valuation')").wait_for(state="visible", timeout=10000)
        assert_no_horizontal_overflow(page, f"{viewport_name} Stage 4")
        wait_for_ui_settle(page)
        p4 = os.path.join(ctx.screenshots_dir, f"{viewport_name}_04_stage4_intel.png")
        page.screenshot(path=p4, full_page=True)
        saved_paths.append(p4)

        # Assert 0 unexpected console/page errors BEFORE intentional synthetic 404 screenshot
        assert len(page_errors) == 0, f"{viewport_name} uncaught page errors: {page_errors}"
        assert len(console_errors) == 0, f"{viewport_name} unexpected console errors: {console_errors}"

        # 5. Error Recovery screenshot via controlled 404 route
        page.locator("button:has-text('Retake Assessment')").click()
        page.locator("h1:has-text('Resume Intake & Parsing')").wait_for(state="visible", timeout=5000)
        upload_and_reach_stage2(page, ctx, user_id=f"e2e_{viewport_name}_err", allow_live_probe=False)
        page.route(
            "**/api/start-test",
            lambda r: r.fulfill(status=404, content_type="application/json", body=json.dumps({"detail": "E2E visual fault probe"})),
        )
        page.locator("#btn-proceed-test").click()
        page.locator("#error-recovery-view").wait_for(state="visible", timeout=8000)
        page.locator("#error-recovery-view h1:has-text('Test Generation Failed')").wait_for(state="visible", timeout=5000)
        wait_for_ui_settle(page)
        assert_no_horizontal_overflow(page, f"{viewport_name} Error Recovery")
        p5 = os.path.join(ctx.screenshots_dir, f"{viewport_name}_05_error_recovery.png")
        page.screenshot(path=p5, full_page=True)
        saved_paths.append(p5)
        page.unroute("**/api/start-test")

        for sp in saved_paths:
            sz = os.path.getsize(sp)
            assert sz > 10240, f"Screenshot too small ({sz}B <= 10KB): {sp}"
        return f"5 screenshots (>10KB), 0 overflow, 0 console/page errors"
    finally:
        bctx.close()


def run_tier_4(browser: Browser, ctx: SuiteContext) -> None:
    print("\n" + "=" * 84)
    print(" TIER 4: REAL-WORLD E2E SCENARIOS (Desktop 1440x900 & Mobile 375x812 + Screenshots)")
    print("=" * 84)
    probe_atlas_via_health_or_skills(ctx)

    record_case(
        ctx,
        4,
        "T4.1",
        "Desktop (1440x900) full 4-stage walkthrough + Error Recovery screenshots (F14)",
        lambda: run_walkthrough(browser, ctx, "desktop", 1440, 900, mobile=False),
    )
    record_case(
        ctx,
        4,
        "T4.2",
        "Mobile (375x812) full 4-stage walkthrough + Error Recovery screenshots (F14)",
        lambda: run_walkthrough(browser, ctx, "mobile", 375, 812, mobile=True),
    )


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Opaque-box 4-Tier Playwright E2E Suite for ResuListic TE Hardware SPA")
    p.add_argument("--base-url", default="", help="Existing server base URL (e.g. http://127.0.0.1:8000). Omit to auto-launch uvicorn.")
    p.add_argument("--require-atlas", action="store_true", help="Fail immediately if MongoDB Atlas is unreachable on /api/parse-resume.")
    p.add_argument("--screenshots-dir", default=DEFAULT_SCREENSHOTS_DIR, help="Output directory for Tier 4 screenshots.")
    p.add_argument("--tiers", default="1,2,3,4", help="Comma-separated tiers to run (default: 1,2,3,4).")
    p.add_argument("--headed", action="store_true", help="Run Chromium in headed mode.")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    tiers_to_run = {int(t.strip()) for t in args.tiers.split(",") if t.strip()}
    pdf_path, is_temp_pdf = make_temp_pdf_if_needed()
    proc: Optional[subprocess.Popen[str]] = None
    uvicorn_log_path: Optional[str] = None

    try:
        if args.base_url:
            base_url = args.base_url.rstrip("/")
            health = wait_for_health(base_url, timeout_s=10.0)
            print(f"[INFO] Targeting external server {base_url} (health={health})", flush=True)
        else:
            proc, base_url, uvicorn_log_path = start_uvicorn_server()
            print(f"[INFO] Started managed uvicorn server at {base_url}", flush=True)

        ctx = SuiteContext(
            base_url=base_url,
            require_atlas=bool(args.require_atlas),
            screenshots_dir=args.screenshots_dir,
            pdf_path=pdf_path,
        )

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not args.headed)
            try:
                if 1 in tiers_to_run:
                    run_tier_1(browser, ctx)
                if 2 in tiers_to_run:
                    run_tier_2(browser, ctx)
                if 3 in tiers_to_run:
                    run_tier_3(browser, ctx)
                if 4 in tiers_to_run:
                    run_tier_4(browser, ctx)
            finally:
                browser.close()

        passed = sum(1 for r in ctx.results if r.passed)
        total = len(ctx.results)
        failed = [r for r in ctx.results if not r.passed]

        print("\n" + "=" * 84)
        print(f" E2E SUITE SUMMARY: {passed}/{total} PASSED | {len(failed)} FAILED")
        if ctx.atlas_reachable is True:
            print(" ATLAS STATUS: REACHABLE (live /api/parse-resume verified)")
        elif ctx.atlas_reachable is False:
            print(f" ATLAS STATUS: UNREACHABLE -> route-fallback used for /api/parse-resume ({ctx.atlas_note})")
        else:
            print(" ATLAS STATUS: NOT PROBED")
        print("=" * 84)

        if failed:
            for f in failed:
                print(f"  - FAIL [{f.case_id}] {f.title}: {f.details}")
            return 1
        return 0
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if uvicorn_log_path and os.path.exists(uvicorn_log_path):
            try:
                os.remove(uvicorn_log_path)
            except OSError:
                pass
        if is_temp_pdf and os.path.exists(pdf_path):
            os.remove(pdf_path)


if __name__ == "__main__":
    sys.exit(main())
