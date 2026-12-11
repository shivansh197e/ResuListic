# API reference

All `/api/*` routes except `/api/health`, `/api/auth/request-otp`, `/api/auth/verify-otp`, `/api/auth/login/password`, `/api/auth/signup/request-otp`, and `/api/auth/signup/verify-otp` require a valid `HttpOnly` session cookie (`__Host-session` over HTTPS or `resulistic_session` over local HTTP). State-changing `POST` and `DELETE` routes also require the `X-CSRF-Token` header matching the `resulistic_csrf` cookie.

## Health and frontend

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/` | Public | Serves the production SPA (`static/index.html`) |
| `GET` | `/api/health` | Public | Returns `{"status": "online", "message": "ResuListic backend operational", "server_time": "..."}` |

## Authentication (`/api/auth/*`)

| Method | Path | Auth / CSRF | Description |
|---|---|---|---|
| `POST` | `/api/auth/request-otp` | Public | Validates/normalizes email, enforces IP & email rate limits, sends 6-digit OTP (10m TTL) |
| `POST` | `/api/auth/verify-otp` | Public | Atomically redeems OTP (`find_one_and_update`), creates/loads user, sets session & CSRF cookies |
| `POST` | `/api/auth/login/password` | Public | Verifies email + Argon2id password, enforces IP & email rate limits, sends 6-digit MFA OTP (10m TTL) |
| `POST` | `/api/auth/signup/request-otp` | Public | Validates full name, email, password (Argon2id), E.164 phone, and TOS acceptance; sends 6-digit signup OTP (10m TTL) |
| `POST` | `/api/auth/signup/verify-otp` | Public | Atomically redeems `signup_otp`, persists new user account, sets session & CSRF cookies |
| `GET` | `/api/auth/me` | Session | Returns authenticated user (`user_id`, `email`, `email_masked`, `full_name`, `phone_e164`, `email_verified`, `consent_version`) and `server_time` |
| `POST` | `/api/auth/ping` | Session + CSRF | Heartbeat extending sliding 30m idle expiry during 120m exams; returns `ok`, `idle_expires_at`, `absolute_expires_at`, `server_time` |
| `POST` | `/api/auth/logout` | Session + CSRF | Deletes current session in MongoDB and clears cookies |
| `POST` | `/api/auth/logout-all` | Session + CSRF | Deletes all active sessions for the user (`delete_many`) and clears cookies |
| `POST` | `/api/auth/email-change/request` | Session + CSRF | Requires fresh auth (10m); alerts old email and sends single-use token to new email |
| `POST` | `/api/auth/email-change/confirm` | Session + CSRF | Atomically redeems token filtered by `user_id`, updates `email_raw` / `email_canonical`, revokes all prior sessions, rotates session ID |
| `DELETE` | `/api/auth/account` | Session + CSRF | Requires 10m re-auth; scrubs PII (`full_name`, `phone_e164`, `password_hash`, `mfa_methods`), cascade-deletes across all user collections + RAM caches, clears cookies; returns `503` fail-closed on DB failure |

### Example: `POST /api/auth/request-otp`

Request:
```json
{ "email": "candidate@example.com", "marketing_opt_in": false, "consent_accepted": true }
```
Success (`200 OK`):
```json
{
  "message": "If that email is valid, a 6-digit verification code has been sent.",
  "expires_in_seconds": 600,
  "cooldown_seconds": 30
}
```
Validation / rate-limit errors: `422 Unprocessable Entity` (non-string or malformed email), `429 Too Many Requests`.

## Resume and skills

| Method | Path | Auth / CSRF | Description |
|---|---|---|---|
| `POST` | `/api/parse-resume` | Session + CSRF | Multipart form (`user_id`, `file`: `.pdf`, `.docx`, `.png`, `.jpg`, `.jpeg`, `<= 10 MB`); parses and stores in `resumes` |
| `GET` | `/api/user-skills/{user_id}` | Session | Returns canonicalized `high_confidence` and `medium_confidence` skill lists |

## Assessments and grading

| Method | Path | Auth / CSRF | Description |
|---|---|---|---|
| `POST` | `/api/start-test` | Session + CSRF | Starts a 25-question, 120-minute assessment (`mode`: `"live"` or `"mock"`) |
| `POST` | `/api/submit-test` | Session + CSRF | Grades MCQs and coding submissions, enforces deadline, persists to `test_submissions` |
| `POST` | `/api/evaluate` | Session + CSRF | Grades a single code submission via Groq LLM-as-a-Judge (or deterministic mock when `mock=true`) |

### Example: `POST /api/start-test`

Request (`StartTestRequest`):
```json
{ "user_id": "usr_a1b2c3d4e5f6", "selected_skills": ["Python", "React", "FastAPI"], "mode": "live" }
```
Errors: `401 Unauthorized` (missing/expired session), `403 Forbidden` (missing/invalid `X-CSRF-Token`), `404 Not Found` (resume not found when `selected_skills` omitted).

## Career intelligence

| Method | Path | Auth / CSRF | Description |
|---|---|---|---|
| `POST` | `/api/predict-domain` | Session + CSRF | Predicts primary job domain and career-switch recommendations (`PredictDomainRequest`) |
| `POST` | `/api/predict-salary` | Session + CSRF | Predicts salary range and market positioning (`PredictSalaryRequest`) |
