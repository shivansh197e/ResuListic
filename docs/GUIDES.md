# How-to guides and troubleshooting

## Configure transactional email for OTP delivery

1. Choose an email provider in `.env` by setting `AUTH_EMAIL_PROVIDER` to `resend`, `postmark`, `smtp`, or `ses`.
2. Set `AUTH_EMAIL_FROM` to a dedicated transactional subdomain (for example, `no-reply@auth.yourdomain.com`).
3. Add the provider credentials (`RESEND_API_KEY`, `POSTMARK_SERVER_TOKEN`, or `SMTP_HOST`/`SMTP_PORT`/`SMTP_USER`/`SMTP_PASS`).
4. If you are deploying to production, set `ALLOW_DEV_OTP_PREVIEW=0` and `AUTH_COOKIE_SECURE=1`.
5. Configure the SPF, DKIM, and aligned DMARC DNS records listed in [Auth & DNS setup reference](AUTH_SETUP.md).

## Expose your local server with Cloudflare Quick Tunnel

1. Start FastAPI locally:
   ```powershell
   .\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
   ```
2. Start the tunnel in a second terminal:
   ```powershell
   .\cloudflared.exe tunnel --url http://127.0.0.1:8000
   ```
3. Open the generated `https://*.trycloudflare.com` URL. Because `X-Forwarded-Proto` is `https`, FastAPI automatically sets the `__Host-session` cookie with `Secure; HttpOnly; SameSite=Strict; Path=/`.

## Troubleshooting

### `ServerSelectionTimeoutError` / `ReplicaSetNoPrimary` on MongoDB Atlas

- **Cause:** Your current public IP is not in **MongoDB Atlas → Security → Network Access**, or the cluster is still completing failover/repair.
- **Fix:** Add your current IP (or `0.0.0.0/0` for development) in Atlas Network Access, wait until the cluster status is **ACTIVE**, and verify with:
  ```powershell
  .\venv\Scripts\python.exe check_db.py
  ```

### Groq `429 rate_limit_exceeded` (`1000 OTPM` on `qwen/qwen3.8-27b`)

- **Cause:** Groq's free `on_demand` tier limits `qwen/qwen3.8-27b` to `1,000` output tokens per minute.
- **Fix:** `ml-services/skill_test/ai_question_generator.py` automatically caps Qwen to 1 fast 3-question batch and generates the remaining 17 MCQs via `openai/gpt-oss-120b` and `openai/gpt-oss-20b`. To run tests without external LLM calls, set `FAST_MOCK_MCQ=1` or `ENABLE_LIVE_AI=0`.

### `401 Unauthorized` or `403 CSRF token mismatch` on `/api/*`

- **Cause:** You called a protected endpoint without signing in via `/api/auth/verify-otp` or without sending the `X-CSRF-Token` header matching the `resulistic_csrf` cookie.
- **Fix:** Sign in through the Login Gateway in the browser, or include the session cookie and `X-CSRF-Token` header obtained via `/api/auth/request-otp` and `/api/auth/verify-otp` (or the `otp_auth_client` fixture in `tests/conftest.py`).
