# System architecture

ResuListic is a single-service FastAPI application backed by MongoDB Atlas (`resulistic_db`), an NLP/ML pipeline in `ml-services/`, and a zero-build Vanilla JS SPA served from `static/`.

## Request and data flow

```mermaid
flowchart LR
    U["Browser SPA (static/index.html + static/auth.js)"] -->|"HTTPS + __Host-session + X-CSRF-Token"| F["FastAPI Server (main.py)"]
    F -->|"Email + OTP Auth & Sessions"| A["Auth Service (ml-services/auth/)"]
    A -->|"Resend / Postmark / SMTP"| M["Transactional Email Provider"]
    A -->|"users, sessions, auth_tokens, rate_limits"| DB[("MongoDB Atlas (resulistic_db)")]
    F -->|"Resume Parsing & Taxonomy"| P["Builder & Extraction (ml-services/)"]
    F -->|"20 AI MCQs + Code Grading"| G["Groq LLMs (qwen3.8-27b / gpt-oss)"]
    F -->|"resumes, test_sessions, test_submissions, submissions"| DB
```

## Key architectural decisions

- **Single database (`resulistic_db`):** All user accounts, server-side sessions, OTP tokens, resumes, question banks, and submissions live in MongoDB via native PyMongo (`pymongo[srv]`).
- **Hardened cookie + CSRF auth:** Session IDs use 256-bit CSPRNG tokens stored hashed in MongoDB and delivered via `HttpOnly; SameSite=Strict; Path=/` cookies (`__Host-session` over HTTPS) paired with a double-submit `X-CSRF-Token` header. No session tokens are stored in `localStorage` or `sessionStorage`.
- **Zero-build production SPA:** `GET /` serves `static/index.html` and `/static/auth.js` directly from FastAPI without requiring a Node build step at runtime.
- **Resilient degradation:** If MongoDB Atlas loses its Primary node (`ReplicaSetNoPrimary`), `AuthStore` trips a 30-second circuit breaker to an in-memory store, `/api/parse-resume` caches parsed profiles in `_parsed_resumes`, and `/api/start-test` builds live-AI sessions in `_mock_sessions`.

## Top-level directory map

| Path | Purpose |
|---|---|
| `main.py` | FastAPI entry point, middleware, auth dependencies, and all `/api/*` routes |
| `ml-services/auth/` | Email + OTP authentication, OWASP email normalization, PyMongo `AuthStore`, and mailers |
| `ml-services/builder/` | Resume document assembly (`build_resume_document`) |
| `ml-services/extraction/` | Skill taxonomy normalization (`get_canonical_skill`, `get_subtopics`) |
| `ml-services/skill_test/` | Test session orchestration, Groq MCQ generation, code evaluation, and mock sessions |
| `ml-services/job_predictor/` | Job domain classification and career switch recommendations |
| `ml-services/salary_predictor/` | Salary band prediction (`predict_salary`, `predict_salary_for_user`) |
| `ml-services/schema/` | Pydantic request/response and MongoDB document models |
| `static/` | Production Vanilla JS SPA (`index.html`, `auth.js`, SVG brand assets) |
| `frontend/` | Optional React + Tailwind source workspace |
| `tests/` | Unit, integration, adversarial, and auth security test suites |
| `scripts/` | UI parity, visual, and E2E verification scripts |
| `docs/` | Architecture, API reference, data model, guides, and auth setup documentation |
