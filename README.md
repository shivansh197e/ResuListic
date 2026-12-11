# ResuListic

ResuListic is an AI-powered resume intelligence and timed technical assessment platform for engineering candidates and hiring teams.

## Core features and tech stack

- **Email + Password + 6-digit OTP authentication:** Passwordless OTP and Argon2id password + 6-digit MFA OTP flows with `HttpOnly` server-side MongoDB sessions, CSRF protection, rate limiting, and DPDP/GDPR account deletion.
- **Resume parsing & skill taxonomy:** Extracts skills, experience, and contact metadata from PDF, DOCX, PNG, and JPG resumes using `pdfplumber`, `PyMuPDF`, `python-docx`, `RapidOCR`/`pytesseract`, and `spaCy`.
- **25-question timed assessments:** Combines 20 AI-generated MCQs (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`, `openai/gpt-oss-20b` via Groq) with 5 coding/subjective problems and a 120-minute deadline.
- **Automated code grading & career intelligence:** Evaluates code submissions against a FAANG-style rubric and predicts job domains and salary bands (`scikit-learn`).
- **Stack:** Python 3.12+, FastAPI, PyMongo (`resulistic_db` on MongoDB Atlas), and a zero-build Vanilla JS SPA (`static/index.html` + `static/auth.js`).

## Quickstart

### Prerequisites

- Python 3.10 or later (tested on Python 3.12)
- A MongoDB Atlas cluster (or MongoDB 6.0+ URI)
- A Groq API key (`GROQ_API_KEY`) for live MCQ generation and code grading

### Install and run locally

1. Clone the repository and create a virtual environment:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python -m spacy download en_core_web_md
   ```
2. Copy `.env.example` to `.env` and fill in `MONGODB_URI`, `AUTH_SECRET`, and `GROQ_API_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
3. Start the FastAPI server:
   ```powershell
   .\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
   ```
4. Open `http://127.0.0.1:8000/` in your browser. You will land on the **Email + OTP Login Gateway** (`AUTH_EMAIL_PROVIDER=console` displays a `dev_otp` preview banner locally until you configure Resend, Postmark, or SMTP).

## Running tests and common scripts

- **Linting & unit/security suite** (Auth, DPDP, IDOR, CSRF, parsing, taxonomy, and regressions — uses real OTP fixtures in `tests/conftest.py` with `DISABLE_AUTH_FOR_TESTS=0`):
  ```powershell
  ruff check .
  $env:DISABLE_AUTH_FOR_TESTS='0'; pytest tests/unit tests/security -v --cov=main --cov=ml-services/auth
  ```
- **Integration & E2E suites:**
  ```powershell
  $env:DISABLE_AUTH_FOR_TESTS='0'; pytest tests/integration -v
  ```
- **Database connectivity check:**
  ```powershell
  python scripts/test_db_crud.py
  python check_db.py
  ```

## Documentation index

- [System architecture](docs/ARCHITECTURE.md) — High-level design, Mermaid data-flow diagram, and directory map.
- [API reference](docs/API_REFERENCE.md) — All HTTP endpoints, auth/CSRF rules, request schemas, and responses.
- [Data model](docs/DATA_MODEL.md) — MongoDB collections, indexes, TTL policies, and Pydantic schemas.
- [How-to guides & troubleshooting](docs/GUIDES.md) — Local setup, email/DNS configuration, deployment, and common error fixes.
- [Auth & DNS setup reference](docs/AUTH_SETUP.md) — Environment variables, MongoDB auth indexes, and SPF/DKIM/DMARC records.
- [Datasets overview](docs/DATASETS.md) — Training datasets and preprocessing pipeline details.
