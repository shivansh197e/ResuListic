# Data model

ResuListic uses a single MongoDB database (`resulistic_db`) accessed via PyMongo (`main.py` and `ml-services/auth/db.py`).

## Authentication collections (`ml-services/auth/db.py`)

### `users`
Stores verified candidate accounts and DPDP/GDPR consent metadata.

- **Key fields:** `_id` (`usr_<hex>`), `email_raw`, `email_canonical`, `full_name`, `phone_e164`, `password_hash` (Argon2id), `email_verified_at`, `created_at`, `updated_at`, `deleted_at`, `consent_version`, `consented_at`, `marketing_opt_in` (boolean, default `false`), `mfa_methods` (`{ passkeys: [], totp_enabled: false }`).
- **Indexes:** `uniq_email_canonical` on `{ email_canonical: 1 }` (`unique: true`).

### `sessions`
Stores server-side session hashes and CSRF token hashes.

- **Key fields:** `_id` (`sess_<hex>`), `session_hash` (HMAC-SHA256 of 256-bit CSPRNG cookie), `csrf_hash`, `user_id`, `email_canonical`, `created_at`, `last_seen_at`, `idle_expires_at` (30m sliding), `absolute_expires_at` (8h cap).
- **Indexes:**
  - `uniq_session_hash` on `{ session_hash: 1 }` (`unique: true`)
  - `idx_sessions_user_id` on `{ user_id: 1 }`
  - `ttl_sessions_abs` on `{ absolute_expires_at: 1 }` (`expireAfterSeconds: 0`)

### `auth_tokens`
Stores hashed single-use OTPs and email-change tokens.

- **Key fields:** `_id` (`tok_<hex>`), `kind` (`"otp"`, `"signup_otp"`, or `"email_change"`), `email_canonical`, `user_id`, `pending_signup` (staged signup metadata for `"signup_otp"`), `target_email_raw`, `target_email_canonical`, `token_hash`, `attempts`, `max_attempts` (5 for OTP, 3 for email change), `created_at`, `expires_at` (10m for OTP, 15m for email change), `used_at`.
- **Indexes:**
  - `idx_auth_token_lookup` on `{ email_canonical: 1, kind: 1, token_hash: 1 }`
  - `idx_auth_token_hash` on `{ token_hash: 1 }`
  - `ttl_auth_tokens` on `{ expires_at: 1 }` (`expireAfterSeconds: 0`)
- **Validation & redemption:** All inputs are coerced to primitive strings by strict Pydantic models (`extra="forbid"`, `strict=True`). Tokens are redeemed atomically with `find_one_and_update` matching `used_at: null` and `expires_at > now`.

### `rate_limits`
Tracks per-IP, per-`email_canonical`, and per-user sliding-window request counts.

- **Key fields:** `_id`, `key`, `count`, `window_start`, `expires_at`.
- **Indexes:** `uniq_rate_limit_key` on `{ key: 1 }` (`unique: true`), `ttl_rate_limits` on `{ expires_at: 1 }` (`expireAfterSeconds: 0`).

## Assessment and resume collections (`main.py`, `ml-services/schema/question_schema.py`)

- **`resumes`:** Parsed resume JSON keyed by `_id` (`user_id`), containing `profile`, `contact`, and `enrichment.skills` (`high`, `medium`).
- **`questions_moderate` & `questions_hard`:** Coding problem bank (`skill`, `index`, `title`, `description`, `source`, `source_url`, `tags`).
- **`solutions`:** Reference solutions (`skill`, `index`, `difficulty`, `reference_solution`, `explanation`).
- **`user_test_state`:** Circular pointer (`_id: { user_id, skill }`, `hard_pointer`, `test_count`, `last_test_at`) to avoid repeating hard questions (`ml-services/skill_test/circular_tracker.py`).
- **`test_sessions`:** Generated 25-question sessions (`session_id`, `user_id`, `mode`, `frontend_payload`, `evaluation_key`, `started_at`, `expires_at`).
- **`test_submissions` & `submissions`:** Submitted full assessments and individual code-judge evaluations.
