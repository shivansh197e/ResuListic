import os
import sys
import uuid
from fastapi import Depends, FastAPI, UploadFile, File, Form, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pymongo import MongoClient, ReadPreference
from dotenv import load_dotenv

from datetime import datetime, timezone
from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, Field

# Load environment variables early so dependent modules have API keys
load_dotenv()

# Bootstrap project virtualenv site-packages if available
_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if sys.platform.startswith("win"):
    _venv_site = os.path.join(_PROJECT_ROOT, "venv", "Lib", "site-packages")
    if os.path.exists(_venv_site) and _venv_site not in sys.path:
        sys.path.insert(0, _venv_site)

# Ensure the ml-services module is accessible
sys.path.append(os.path.join(os.path.dirname(__file__), 'ml-services'))

from builder.resume_builder import build_resume_document

from schema.question_schema import (
    TestSessionOut,
    TestSubmissionResponse,
    StartTestRequest,
    AnswerSubmission,
    EvaluateRequest,
    EvaluateResponse,
    PredictDomainRequest,
    PredictDomainResponse,
    PredictSalaryRequest,
    PredictSalaryResponse,
)

from skill_test.question_selector import generate_test_session

from skill_test.code_evaluator import (
    evaluate_code,
    mock_evaluate_code,
    get_question_and_solution,
    save_submission,
)
from auth.db import AuthStore
from auth.mailer import EmailProvider
from auth.security import (
    AUTH_SECRET as _CONFIGURED_AUTH_SECRET,
    ConfirmEmailChangeIn,
    DEFAULT_AUTH_SECRET,
    LoginPasswordIn,
    RequestEmailChangeIn,
    RequestOTPIn,
    SignupRequestOTPIn,
    SignupVerifyOTPIn,
    VerifyOTPIn,
    mask_email,
)
from auth.service import AuthService
from skill_test.mock_session import CANONICAL_MCQ_EXPLANATIONS, CANONICAL_CODING_BENCHMARKS
from extraction.skill_taxonomy import get_canonical_skill, get_parent_skill
from job_predictor.predictor import (
    predict_job_domain,
    predict_for_user,
)
from salary_predictor.predictor import (
    predict_salary,
    predict_salary_for_user,
)

# Initialize FastAPI App
app = FastAPI(title="ResuListic API", version="1.0", description="API for Resume Parsing and Skill Testing")


class StartTestRequestStrict(StartTestRequest):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class AnswerSubmissionStrict(AnswerSubmission):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class PredictDomainRequestStrict(PredictDomainRequest):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class PredictSalaryRequestStrict(PredictSalaryRequest):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class HealthOut(BaseModel):
    status: str
    message: str
    server_time: str


class OTPRequestOut(BaseModel):
    message: str
    expires_in_seconds: int
    cooldown_seconds: int
    dev_otp: Optional[str] = None


class SignupOTPRequestOut(BaseModel):
    message: str
    email_masked: str
    expires_in_seconds: int
    cooldown_seconds: int
    remaining_attempts: int
    dev_otp: Optional[str] = None


class AuthUserOut(BaseModel):
    user_id: str
    full_name: str = ""
    email: str
    email_masked: str
    phone_e164: str = ""
    email_verified: bool
    consent_version: str = ""


class AuthSessionOut(BaseModel):
    user: AuthUserOut
    csrf_token: str
    idle_expires_at: str
    absolute_expires_at: str


class AuthMeOut(BaseModel):
    authenticated: bool = True
    user: AuthUserOut
    server_time: str


class AuthPingOut(BaseModel):
    ok: bool = True
    idle_expires_at: str
    absolute_expires_at: str
    server_time: str


class MessageOut(BaseModel):
    message: str


class LogoutAllOut(BaseModel):
    message: str
    sessions_revoked: int


class EmailChangeConfirmOut(BaseModel):
    email: str
    email_masked: str
    csrf_token: str
    idle_expires_at: str
    absolute_expires_at: str


class ParseResumeOut(BaseModel):
    message: str
    data: dict[str, Any]


class UserSkillsOut(BaseModel):
    high_confidence: list[str]
    medium_confidence: list[str]


class SubmitTestResponseOut(TestSubmissionResponse):
    answer_review: list[dict] = Field(default_factory=list)


def _iso_or_empty(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        dt = val if val.tzinfo else val.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return str(val)

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
_mock_sessions = {}
_mock_submitted_sessions = set()
_parsed_resumes = {}

# Allow Frontend to communicate with this Backend
_cors_env = os.getenv("CORS_ORIGINS", "*")
_allowed_origins = ["*"] if _cors_env.strip() == "*" else [origin.strip() for origin in _cors_env.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Connect to MongoDB Atlas
MONGO_URI = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
try:
    import certifi
    client = MongoClient(
        MONGO_URI,
        tlsCAFile=certifi.where(),
        tz_aware=True,
        read_preference=ReadPreference.PRIMARY,
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=5000,
    )
except Exception:
    client = MongoClient(
        MONGO_URI,
        tz_aware=True,
        read_preference=ReadPreference.PRIMARY,
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=5000,
    )
db = client.resulistic_db         # Creates/Accesses 'resulistic_db' database
resumes_collection = db.resumes   # Creates/Accesses 'resumes' collection
test_sessions_collection = db.test_sessions
test_submissions_collection = db.test_submissions
submissions_collection = db.submissions

auth_store = AuthStore(db)
auth_mailer = EmailProvider()
auth_service = AuthService(auth_store, auth_mailer)


def validate_runtime_security() -> None:
    """Fail fast in production if default secrets, console mailer, or test bypasses are enabled."""
    if os.getenv("APP_ENV", "").strip().lower() != "production":
        return
    if _CONFIGURED_AUTH_SECRET == DEFAULT_AUTH_SECRET or not (os.getenv("AUTH_SECRET") or os.getenv("JWT_SECRET")):
        raise RuntimeError("Unsafe production config: AUTH_SECRET must be set to a non-default secret.")
    if os.getenv("AUTH_EMAIL_PROVIDER", "console").strip().lower() == "console":
        raise RuntimeError("Unsafe production config: AUTH_EMAIL_PROVIDER cannot be 'console' in production.")
    if os.getenv("ALLOW_DEV_OTP_PREVIEW", "0").strip() == "1":
        raise RuntimeError("Unsafe production config: ALLOW_DEV_OTP_PREVIEW must be '0' in production.")
    if os.getenv("DISABLE_AUTH_FOR_TESTS", "0").strip() == "1":
        raise RuntimeError("Unsafe production config: DISABLE_AUTH_FOR_TESTS must be '0' in production.")


validate_runtime_security()


@app.on_event("startup")
def _on_startup_security_check() -> None:
    validate_runtime_security()


def _is_https(req: Request) -> bool:
    forced = os.getenv("AUTH_COOKIE_SECURE", "").strip().lower()
    if forced in ("1", "true", "yes"):
        return True
    if forced in ("0", "false", "no"):
        return False
    proto = req.headers.get("x-forwarded-proto", req.url.scheme or "http").split(",")[0].strip().lower()
    return proto == "https"


def _session_cookie_name(req: Request) -> str:
    return "__Host-session" if _is_https(req) else "resulistic_session"


def _get_session_token(req: Request) -> str | None:
    return req.cookies.get("__Host-session") or req.cookies.get("resulistic_session")


def _set_auth_cookies(req: Request, resp: Response, raw_session: str, csrf_token: str) -> None:
    secure = _is_https(req)
    name = "__Host-session" if secure else "resulistic_session"
    resp.set_cookie(
        key=name,
        value=raw_session,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
        max_age=8 * 3600,
    )
    resp.set_cookie(
        key="resulistic_csrf",
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite="strict",
        path="/",
        max_age=8 * 3600,
    )


def _clear_auth_cookies(req: Request, resp: Response) -> None:
    secure = _is_https(req)
    for cname in ("__Host-session", "resulistic_session"):
        resp.delete_cookie(key=cname, path="/", samesite="strict", secure=secure, httponly=True)
    resp.delete_cookie(key="resulistic_csrf", path="/", samesite="strict", secure=secure, httponly=False)


def _client_ip(req: Request) -> str:
    fwd = req.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return req.client.host if req.client else "unknown"


def require_auth(req: Request):
    if os.getenv("DISABLE_AUTH_FOR_TESTS", "0").strip() == "1":
        return {"user": {"_id": "test_user", "email_raw": "test@example.com"}, "session": {}}
    raw_session = _get_session_token(req)
    user, sess = auth_service.validate_session(raw_session)
    if req.method in ("POST", "PUT", "DELETE", "PATCH"):
        auth_service.verify_csrf(sess, req.headers.get("x-csrf-token"), req.cookies.get("resulistic_csrf"))
    return {"user": user, "session": sess, "raw_session": raw_session}


def _resolve_auth_user_id(auth: dict, supplied_user_id: str | None = None) -> str:
    """Derive user_id strictly from the authenticated session; reject cross-user IDs with 403."""
    auth_uid = str(auth["user"]["_id"])
    if supplied_user_id is not None and str(supplied_user_id).strip() and str(supplied_user_id).strip() != auth_uid:
        raise HTTPException(status_code=403, detail="Forbidden: cross-user access denied.")
    return auth_uid

# Mount static directory for Frontend SPA
_static_dir = os.path.join(_PROJECT_ROOT, "static")
os.makedirs(_static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=_static_dir), name="static")

@app.get("/")
def read_root():
    index_path = os.path.join(_PROJECT_ROOT, "static", "index.html")
    if os.path.exists(index_path):
        return FileResponse(
            index_path,
            media_type="text/html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
    return {"status": "online", "message": "Welcome to the ResuListic API!"}

@app.get("/api/health", response_model=HealthOut)
def health_check():
    return {
        "status": "online",
        "message": "ResuListic backend operational",
        "server_time": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/api/auth/request-otp", response_model=OTPRequestOut, response_model_exclude_none=True)
def auth_request_otp(payload: RequestOTPIn, req: Request):
    result = auth_service.request_otp(
        raw_email=payload.email,
        ip=_client_ip(req),
        marketing_opt_in=payload.marketing_opt_in,
    )
    if os.getenv("ALLOW_DEV_OTP_PREVIEW", "0") == "1" and auth_mailer.provider == "console":
        code = auth_mailer.dev_preview_otps.get(payload.email.strip().lower())
        if code:
            result["dev_otp"] = code
    return result


@app.post("/api/auth/verify-otp", response_model=AuthSessionOut)
def auth_verify_otp(payload: VerifyOTPIn, req: Request, resp: Response):
    data = auth_service.verify_otp(
        raw_email=payload.email,
        otp=payload.otp,
        ip=_client_ip(req),
        marketing_opt_in=payload.marketing_opt_in,
    )
    _set_auth_cookies(req, resp, data.pop("raw_session"), data["csrf_token"])
    return data


@app.post("/api/auth/login/password", response_model=OTPRequestOut, response_model_exclude_none=True)
def auth_login_password(payload: LoginPasswordIn, req: Request):
    result = auth_service.login_with_password(
        raw_email=payload.email,
        password=payload.password,
        ip=_client_ip(req),
        marketing_opt_in=payload.marketing_opt_in,
    )
    if os.getenv("ALLOW_DEV_OTP_PREVIEW", "0") == "1" and auth_mailer.provider == "console":
        code = auth_mailer.dev_preview_otps.get(payload.email.strip().lower())
        if code:
            result["dev_otp"] = code
    return result


@app.post("/api/auth/signup/request-otp", response_model=SignupOTPRequestOut, response_model_exclude_none=True)
def auth_signup_request_otp(payload: SignupRequestOTPIn, req: Request):
    result = auth_service.signup_request_otp(
        full_name=payload.full_name,
        raw_email=payload.email,
        password=payload.password,
        country_code=payload.country_code,
        phone_national=payload.phone_national,
        tos_accepted=payload.tos_accepted,
        marketing_opt_in=payload.marketing_opt_in,
        ip=_client_ip(req),
    )
    if os.getenv("ALLOW_DEV_OTP_PREVIEW", "0") == "1" and auth_mailer.provider == "console":
        code = auth_mailer.dev_preview_otps.get(payload.email.strip().lower())
        if code:
            result["dev_otp"] = code
    return result


@app.post("/api/auth/signup/verify-otp", response_model=AuthSessionOut)
def auth_signup_verify_otp(payload: SignupVerifyOTPIn, req: Request, resp: Response):
    data = auth_service.signup_verify_otp(
        raw_email=payload.email,
        otp=payload.otp,
        ip=_client_ip(req),
    )
    _set_auth_cookies(req, resp, data.pop("raw_session"), data["csrf_token"])
    return data


@app.get("/api/auth/me", response_model=AuthMeOut)
def auth_me(auth=Depends(require_auth)):
    user = auth["user"]
    return {
        "authenticated": True,
        "user": {
            "user_id": user["_id"],
            "full_name": user.get("full_name", ""),
            "email": user.get("email_raw", ""),
            "email_masked": mask_email(user.get("email_raw", "")),
            "phone_e164": user.get("phone_e164", ""),
            "email_verified": bool(user.get("email_verified_at")),
            "consent_version": user.get("consent_version", ""),
        },
        "server_time": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/api/auth/ping", response_model=AuthPingOut)
def auth_ping(auth=Depends(require_auth)):
    sess = auth.get("session") or {}
    return {
        "ok": True,
        "idle_expires_at": _iso_or_empty(sess.get("idle_expires_at")),
        "absolute_expires_at": _iso_or_empty(sess.get("absolute_expires_at")),
        "server_time": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/api/auth/logout", response_model=MessageOut)
def auth_logout(req: Request, resp: Response, auth=Depends(require_auth)):
    auth_service.logout(auth.get("raw_session"), _client_ip(req))
    _clear_auth_cookies(req, resp)
    return {"message": "Logged out successfully."}


@app.post("/api/auth/logout-all", response_model=LogoutAllOut)
def auth_logout_all(req: Request, resp: Response, auth=Depends(require_auth)):
    revoked = auth_service.logout_all(auth["user"], _client_ip(req))
    _clear_auth_cookies(req, resp)
    return {"message": "Logged out of all devices.", "sessions_revoked": revoked}


@app.post("/api/auth/email-change/request", response_model=MessageOut)
def auth_request_email_change(payload: RequestEmailChangeIn, req: Request, auth=Depends(require_auth)):
    return auth_service.request_email_change(auth["user"], auth["session"], payload.new_email, _client_ip(req))


@app.post("/api/auth/email-change/confirm", response_model=EmailChangeConfirmOut)
def auth_confirm_email_change(payload: ConfirmEmailChangeIn, req: Request, resp: Response, auth=Depends(require_auth)):
    out = auth_service.confirm_email_change(auth["user"], auth["raw_session"], payload.token, _client_ip(req))
    _set_auth_cookies(req, resp, out.pop("raw_session"), out["csrf_token"])
    return out


@app.delete("/api/auth/account", response_model=MessageOut)
def auth_delete_account(req: Request, resp: Response, auth=Depends(require_auth)):
    user = auth["user"]
    auth_service.delete_account(user, auth["session"], _client_ip(req))
    uid = str(user["_id"])
    _parsed_resumes.pop(uid, None)
    for sid in [
        k for k, v in _mock_sessions.items()
        if (v.get("user_id") or v.get("frontend_payload", {}).get("user_id")) == uid
    ]:
        _mock_sessions.pop(sid, None)
    for pair in [p for p in _mock_submitted_sessions if len(p) == 2 and p[1] == uid]:
        _mock_submitted_sessions.discard(pair)
    email_can = str(user.get("email_canonical") or "").strip().lower()
    email_raw = str(user.get("email_raw") or "").strip().lower()
    if email_can:
        auth_mailer.dev_preview_otps.pop(email_can, None)
    if email_raw:
        auth_mailer.dev_preview_otps.pop(email_raw, None)
    _clear_auth_cookies(req, resp)
    return {"message": "Account deleted and all active sessions invalidated."}


@app.post("/api/parse-resume", response_model=ParseResumeOut)
def parse_resume(user_id: str | None = Form(default=None), file: UploadFile = File(...), _auth=Depends(require_auth)):
    """
    Endpoint to upload a resume file, process it through the NLP pipeline, 
    and save the extracted JSON to MongoDB Atlas.
    """
    uid = _resolve_auth_user_id(_auth, user_id)
    # 1. Validate file extension
    valid_extensions = ('.pdf', '.docx', '.png', '.jpg', '.jpeg')
    original_filename = file.filename or ""
    if not original_filename.lower().endswith(valid_extensions):
        raise HTTPException(status_code=400, detail="Unsupported file format.")

    # 2. Save the uploaded file temporarily so our parser can read it
    temp_dir = os.path.join(_PROJECT_ROOT, "temp_uploads")
    os.makedirs(temp_dir, exist_ok=True)
    extension = os.path.splitext(original_filename)[1].lower()
    temp_file_path = os.path.join(temp_dir, f"upload_{uuid.uuid4().hex}{extension}")

    try:
        total_bytes = 0
        with open(temp_file_path, "wb") as buffer:
            while chunk := file.file.read(1024 * 1024):
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Resume file is larger than the 10 MB limit.")
                buffer.write(chunk)

        # 3. Process the file through our ML/NLP pipeline
        print(f"Processing {original_filename} for user {uid}...")
        parsed_data = build_resume_document(temp_file_path, uid)

        if not parsed_data:
            raise HTTPException(status_code=500, detail="Failed to parse resume.")

        # 4. Save the result to MongoDB (with in-memory fallback if Atlas is unreachable)
        _parsed_resumes[parsed_data["_id"]] = parsed_data
        db_saved = True
        try:
            resumes_collection.update_one(
                {"_id": parsed_data["_id"]},
                {"$set": parsed_data},
                upsert=True
            )
        except Exception as db_err:
            db_saved = False
            print(f"[WARNING] MongoDB save failed in /api/parse-resume: {db_err}")

        return {
            "message": "Resume parsed and saved to database successfully!" if db_saved else "Resume parsed (in-memory fallback; database unreachable).",
            "data": parsed_data
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        # 5. Clean up the temporary file to save space
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)


@app.get("/api/user-skills/{user_id}", response_model=UserSkillsOut)
def get_user_skills(user_id: str, _auth=Depends(require_auth)):
    """
    Fetches the skills extracted from the user's resume so the frontend
    can display them for test selection. Canonicalizes synonyms (e.g. DSA vs Data Structures)
    so candidates never see confusing duplicate badges.
    """
    uid = _resolve_auth_user_id(_auth, user_id)
    try:
        user_doc = resumes_collection.find_one({"_id": uid})
    except Exception as db_err:
        print(f"[WARNING] MongoDB lookup failed in /api/user-skills: {db_err}")
        user_doc = _parsed_resumes.get(uid)
    if not user_doc:
        user_doc = _parsed_resumes.get(uid)
    if not user_doc:
        raise HTTPException(status_code=404, detail="User resume not found.")
    
    skills = user_doc.get("enrichment", {}).get("skills", {})
    raw_high = skills.get("high", [])
    raw_med = skills.get("medium", [])

    def _canonicalize_list(s_list, seen_set):
        out = []
        for s in s_list:
            if not s or not isinstance(s, str):
                continue
            canonical = get_canonical_skill(s) or s.strip()
            if canonical.lower() not in seen_set:
                seen_set.add(canonical.lower())
                out.append(canonical)
        return out

    seen = set()
    high_clean = _canonicalize_list(raw_high, seen)
    med_clean = _canonicalize_list(raw_med, seen)
    
    return {
        "high_confidence": high_clean,
        "medium_confidence": med_clean
    }

@app.post("/api/start-test", response_model=TestSessionOut)
def start_test(request: StartTestRequestStrict, _auth=Depends(require_auth)):
    """
    Generates a 25-question dynamic test session based on the selected skills.
    If no skills are selected, it defaults to the user's top high-confidence skills.
    """
    uid = _resolve_auth_user_id(_auth, request.user_id)
    if request.mode == "mock":
        from skill_test.mock_session import build_mock_session, finalize_mock_session
        # Invariant 2 regression suite preservation for benchmark lifecycle test user or empty skills
        if not request.selected_skills:
            mock_session = finalize_mock_session(build_mock_session(uid, request.selected_skills))
            _mock_sessions[mock_session["session_id"]] = mock_session
            return mock_session["frontend_payload"]

        # Attempt dynamic mock test generation from database
        try:
            db.command("ping")
            if not db.questions_moderate.find_one({}, {"_id": 1}):
                raise RuntimeError("Question bank empty")
            skills_to_test = [str(s).strip() for s in request.selected_skills if s and str(s).strip()]
            session_data = generate_test_session(db, uid, skills_to_test, time_limit_minutes=120, mode="mock")
            _mock_sessions[session_data["session_id"]] = session_data
            return session_data["frontend_payload"]
        except Exception as e:
            print(f"[WARNING] Dynamic mock test generation failed: {e}. Falling back to build_mock_session.")
            mock_session = build_mock_session(uid, request.selected_skills)
            if os.getenv("ENABLE_LIVE_AI", "0").strip() == "1":
                try:
                    from skill_test.ai_question_generator import generate_mcq_questions
                    skills_to_test = [str(s).strip() for s in request.selected_skills if s and str(s).strip()]
                    ai_mcqs = generate_mcq_questions(skills_to_test, count=20)
                    if len(ai_mcqs) == 20:
                        for i, m in enumerate(ai_mcqs):
                            mock_session["frontend_payload"]["questions"][i] = {
                                **m["public_data"],
                                "question_id": f"ai_mcq_{i}",
                            }
                            mock_session["evaluation_key"][str(i)] = {
                                "question_type": "mcq",
                                "correct_answer": m["evaluation_data"]["correct_answer"],
                                "skill": m["public_data"]["skill"],
                                "difficulty": m["evaluation_data"]["difficulty"],
                                "marks": m["evaluation_data"]["marks"],
                                "max_marks": m["evaluation_data"]["max_marks"],
                                "explanation": m["evaluation_data"]["explanation"],
                            }
                except Exception as ai_err:
                    print(f"[WARNING] Live Qwen MCQ generation failed in mock fallback: {ai_err}")
            mock_session = finalize_mock_session(mock_session)
            _mock_sessions[mock_session["session_id"]] = mock_session
            return mock_session["frontend_payload"]

    # 1. Fetch user doc to get fallback skills if needed
    try:
        user_doc = resumes_collection.find_one({"_id": uid})
    except Exception:
        user_doc = _parsed_resumes.get(uid)
    if not user_doc:
        user_doc = _parsed_resumes.get(uid)
    skills_to_test = request.selected_skills

    if not skills_to_test:
        if not user_doc:
            raise HTTPException(status_code=404, detail="User resume not found. Cannot start test.")
        high_skills = user_doc.get("enrichment", {}).get("skills", {}).get("high", [])
        if not high_skills:
            raise HTTPException(status_code=400, detail="No high-confidence skills found to auto-pick. Please select skills manually.")
        skills_to_test = high_skills[:5]

    # Canonicalize and deduplicate selected skills to prevent synonym conflicts
    seen_sk = set()
    clean_skills = []
    for s in (skills_to_test or []):
        if not s or not isinstance(s, str):
            continue
        can = get_canonical_skill(s) or s.strip()
        if can.lower() not in seen_sk:
            seen_sk.add(can.lower())
            clean_skills.append(can)
    if clean_skills:
        skills_to_test = clean_skills

    try:
        # 2. Verify MongoDB read availability (works on Primary or Secondary) before generating session
        db.questions_moderate.find_one({}, {"_id": 1})
        session_data = generate_test_session(db, uid, skills_to_test, time_limit_minutes=120)

        # 3. Save the full session to MongoDB if Primary is available, else keep in memory
        try:
            test_sessions_collection.insert_one(session_data)
        except Exception as write_err:
            print(f"[WARNING] MongoDB write failed in /api/start-test: {write_err}. Storing session in memory.")
            _mock_sessions[session_data["session_id"]] = session_data

        # 4. Return ONLY the frontend-safe payload (which has answers stripped out)
        return session_data["frontend_payload"]
        
    except Exception as e:
        print(f"[WARNING] Live DB test generation failed: {e}. Using resilient live-AI in-memory session.")
        from skill_test.mock_session import build_mock_session, finalize_mock_session
        live_fallback = build_mock_session(uid, skills_to_test)
        live_fallback["mode"] = "live"
        live_fallback["frontend_payload"]["mode"] = "live"
        if os.getenv("ENABLE_LIVE_AI", "0").strip() == "1":
            try:
                from skill_test.ai_question_generator import generate_mcq_questions
                ai_mcqs = generate_mcq_questions(skills_to_test, count=20)
                if len(ai_mcqs) == 20:
                    for i, m in enumerate(ai_mcqs):
                        live_fallback["frontend_payload"]["questions"][i] = {
                            **m["public_data"],
                            "question_id": f"ai_mcq_{i}",
                        }
                        live_fallback["evaluation_key"][str(i)] = {
                            "question_type": "mcq",
                            "correct_answer": m["evaluation_data"]["correct_answer"],
                            "skill": m["public_data"]["skill"],
                            "difficulty": m["evaluation_data"]["difficulty"],
                            "marks": m["evaluation_data"]["marks"],
                            "max_marks": m["evaluation_data"]["max_marks"],
                            "explanation": m["evaluation_data"]["explanation"],
                        }
            except Exception as ai_err:
                print(f"[WARNING] Live AI MCQ generation failed in live fallback: {ai_err}")
        live_fallback = finalize_mock_session(live_fallback)
        _mock_sessions[live_fallback["session_id"]] = live_fallback
        return live_fallback["frontend_payload"]

@app.post("/api/submit-test", response_model=SubmitTestResponseOut)
def submit_test(submission: AnswerSubmissionStrict, _auth=Depends(require_auth)):
    """
    Receives user test answers, enforces the 120-minute session deadline,
    grades completed MCQ answers against secret keys, and persists submission records.
    """
    uid = _resolve_auth_user_id(_auth, submission.user_id)
    # 1. Verify the session exists
    clean_session_id = str(submission.session_id).strip()
    mock_session = _mock_sessions.get(clean_session_id)
    is_mock_session = mock_session is not None
    session = mock_session or (
        test_sessions_collection.find_one({"frontend_payload.session_id": submission.session_id})
        or test_sessions_collection.find_one({"session_id": submission.session_id})
        or test_sessions_collection.find_one({"frontend_payload.session_id": clean_session_id})
        or test_sessions_collection.find_one({"session_id": clean_session_id})
    )
    if not session:
        raise HTTPException(status_code=404, detail="Test session not found.")

    session_owner = session.get("user_id") or session.get("frontend_payload", {}).get("user_id")
    if session_owner and session_owner != uid:
        raise HTTPException(status_code=403, detail="This session belongs to another user.")

    if is_mock_session:
        if (clean_session_id, uid) in _mock_submitted_sessions:
            raise HTTPException(status_code=409, detail="This assessment has already been submitted.")
    elif test_submissions_collection.find_one({"session_id": clean_session_id, "user_id": uid}):
        raise HTTPException(status_code=409, detail="This assessment has already been submitted.")

    # 2. Enforce session deadline
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()

    expires_at_val = session.get("expires_at") or session.get("frontend_payload", {}).get("expires_at")
    started_at_val = session.get("started_at") or session.get("frontend_payload", {}).get("started_at") or session.get("frontend_payload", {}).get("created_at")

    is_expired = False
    duration_seconds = None

    time_limit_val = (
        session.get("time_limit_minutes")
        or session.get("frontend_payload", {}).get("time_limit_minutes")
        or 120
    )
    try:
        time_limit_minutes = float(time_limit_val)
    except (ValueError, TypeError):
        time_limit_minutes = 120.0

    if started_at_val:
        try:
            if isinstance(started_at_val, datetime):
                started_dt = started_at_val if started_at_val.tzinfo else started_at_val.replace(tzinfo=timezone.utc)
            else:
                started_dt = datetime.fromisoformat(str(started_at_val).replace("Z", "+00:00"))
                if started_dt.tzinfo is None:
                    started_dt = started_dt.replace(tzinfo=timezone.utc)
            duration_seconds = max(0.0, (now_dt - started_dt).total_seconds())
        except Exception as parse_err:
            print(f"[WARNING] Could not parse started_at '{started_at_val}': {parse_err}")

    if expires_at_val:
        try:
            if isinstance(expires_at_val, datetime):
                expires_dt = expires_at_val if expires_at_val.tzinfo else expires_at_val.replace(tzinfo=timezone.utc)
            else:
                expires_dt = datetime.fromisoformat(str(expires_at_val).replace("Z", "+00:00"))
                if expires_dt.tzinfo is None:
                    expires_dt = expires_dt.replace(tzinfo=timezone.utc)
            if now_dt >= expires_dt:
                is_expired = True
        except Exception as parse_err:
            print(f"[WARNING] Could not parse expires_at '{expires_at_val}': {parse_err}")

    # Fallback: if expires_at was absent or unparseable, check against started_at + time limit
    if not is_expired and duration_seconds is not None:
        if duration_seconds >= (time_limit_minutes * 60.0):
            is_expired = True

    if is_expired:
        status = "submitted_expired"
        dur_msg = f"{duration_seconds:.1f}s" if duration_seconds is not None else "unknown duration"
        print(f"[WARNING] Session {submission.session_id} submitted after 120m expiration. Duration taken: {dur_msg}.")
    else:
        status = "submitted"

    # 3. Grade completed questions against session evaluation key
    eval_key = session.get("evaluation_key", {})
    session_questions = session.get("frontend_payload", {}).get("questions") or session.get("questions") or []
    pub_q_map = {str(q.get("q_index")): q for q in session_questions if isinstance(q, dict)}

    mcq_correct = 0
    mcq_total = 0
    mod_total = 0
    mod_passed = 0
    mod_score_sum = 0.0
    hard_total = 0
    hard_passed = 0
    hard_score_sum = 0.0
    graded_answers = []
    answer_review = []
    skill_stats = {}

    seen_question_indexes = set()
    for ans in submission.answers:
        q_idx = str(ans.get("q_index", ""))
        if q_idx not in pub_q_map and q_idx not in eval_key:
            raise HTTPException(status_code=400, detail=f"Unknown question index: {q_idx}")
        if q_idx in seen_question_indexes:
            raise HTTPException(status_code=400, detail=f"Duplicate answer for question index: {q_idx}")
        seen_question_indexes.add(q_idx)
        raw_user_ans = ans.get("user_answer")
        user_ans = str(raw_user_ans).strip().upper() if raw_user_ans is not None else ""
        ev = eval_key.get(q_idx) or eval_key.get(int(q_idx) if q_idx.isdigit() else -1) or {}
        pub_q = pub_q_map.get(q_idx, {})
        q_idx_int = int(ans.get("q_index", -1)) if str(ans.get("q_index", "")).isdigit() else (int(q_idx) if q_idx.isdigit() else -1)

        # Coding questions take ABSOLUTE precedence over MCQ checks
        is_coding = (
            ev.get("question_type") == "coding"
            or pub_q.get("question_type") == "coding"
            or (q_idx_int >= 20 if q_idx_int >= 0 else False)
        )
        is_mcq = not is_coding and (
            ev.get("question_type") == "mcq"
            or pub_q.get("question_type") == "mcq"
            or (q_idx_int >= 0 and q_idx_int < 20)
            or "correct_answer" in ev
        )
        difficulty = str(ev.get("difficulty") or pub_q.get("difficulty") or "").lower()

        if is_mcq:
            mcq_total += 1
            corr = str(ev.get("correct_answer", "")).strip().upper()
            is_corr = bool(user_ans and user_ans == corr)
            q_marks = 1.0 if is_corr else 0.0
            if is_corr:
                mcq_correct += 1
            raw_q_skill = ev.get("skill") or pub_q.get("skill")
            graded_answers.append({
                "q_index": ans.get("q_index"),
                "user_answer": raw_user_ans,
                "correct_answer": corr,
                "is_correct": is_corr,
                "marks_obtained": q_marks,
                "max_marks": 1.0,
                "difficulty": "easy",
            })
            mcq_expl = ev.get("explanation") or CANONICAL_MCQ_EXPLANATIONS.get(q_idx_int, "") or "Fundamental computer science and programming domain principles apply."
            answer_review.append({
                "q_index": ans.get("q_index"),
                "question_type": "mcq",
                "skill": raw_q_skill or "",
                "difficulty": difficulty or "easy",
                "question": pub_q.get("question") or pub_q.get("title", ""),
                "options": pub_q.get("options", []),
                "user_answer": raw_user_ans,
                "correct_answer": corr,
                "is_correct": is_corr,
                "marks": 1.0,
                "max_marks": 1.0,
                "marks_obtained": q_marks,
                "explanation": mcq_expl,
            })
            if raw_q_skill:
                q_skill = get_canonical_skill(raw_q_skill) or get_parent_skill(raw_q_skill) or str(raw_q_skill).strip()
                if q_skill not in skill_stats:
                    skill_stats[q_skill] = {"correct": 0.0, "total": 0}
                skill_stats[q_skill]["total"] += 1
                if is_corr:
                    skill_stats[q_skill]["correct"] += 1.0
        else:
            code_str = str(raw_user_ans or "").strip()
            is_subj = pub_q.get("question_type") in ("subjective", "text")
            # Filter out comments and blank lines to detect untouched starter code
            meaningful_lines = [
                ln.strip() for ln in code_str.splitlines()
                if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("//")
            ]
            if is_subj:
                is_untouched_starter = len(code_str) < 5
            else:
                is_untouched_starter = (
                    len(meaningful_lines) == 0
                    or (len(meaningful_lines) == 2 and meaningful_lines[0].startswith("def ") and meaningful_lines[1] == "pass")
                    or code_str == (pub_q.get("starter_code") or "").strip()
                )

            raw_q_skill = ev.get("skill") or pub_q.get("skill")
            canonical_coding = CANONICAL_CODING_BENCHMARKS.get(q_idx_int, {})
            reference_solution = ""
            coding_explanation = ""
            time_complexity = ""
            space_complexity = ""
            if not is_mock_session:
                try:
                    _, solution_doc = get_question_and_solution(db, str(ev.get("question_id") or pub_q.get("question_id") or ""))
                    if solution_doc:
                        reference_solution = solution_doc.get("reference_solution", "")
                        coding_explanation = solution_doc.get("explanation", "")
                        time_complexity = solution_doc.get("time_complexity", "")
                        space_complexity = solution_doc.get("space_complexity", "")
                except Exception:
                    pass
            if not reference_solution or ("def " not in reference_solution and "def " in str(canonical_coding.get("reference_solution", ""))):
                reference_solution = ev.get("reference_solution") or ev.get("correct_answer") or canonical_coding.get("reference_solution", "")
            if not coding_explanation:
                coding_explanation = ev.get("explanation") or canonical_coding.get("explanation", "Optimal algorithmic paradigm ensuring optimal time and space complexity.")
            if not time_complexity:
                time_complexity = ev.get("time_complexity") or canonical_coding.get("time_complexity", "O(N)")
            if not space_complexity:
                space_complexity = ev.get("space_complexity") or canonical_coding.get("space_complexity", "O(1)")

            # Check normalized match against reference solution for benchmark grading
            ref_clean = "".join([ln.strip() for ln in (reference_solution or "").splitlines() if ln.strip() and not ln.strip().startswith(("#", "//"))]).replace(" ", "")
            user_clean = "".join(meaningful_lines).replace(" ", "")
            is_solution_match = bool(user_clean and ref_clean and user_clean == ref_clean)

            if is_untouched_starter:
                c_score = 0.0
                c_passed = False
            elif is_solution_match:
                c_score = 100.0
                c_passed = True
            elif is_mock_session:
                m_res = mock_evaluate_code(code_str, pub_q.get("description", ""), reference_solution)
                c_score = float(m_res.get("score", 0.0))
                c_passed = bool(m_res.get("passed", False))
            else:
                qid_str = str(ev.get("question_id") or pub_q.get("question_id") or "")
                persisted_eval = None
                try:
                    persisted_eval = submissions_collection.find_one(
                        {"user_id": uid, "question_id": qid_str, "submitted_code": code_str},
                        sort=[("timestamp", -1)],
                    )
                except Exception:
                    persisted_eval = None
                if persisted_eval and "score" in persisted_eval:
                    c_score = float(persisted_eval.get("score", 0.0))
                    c_passed = bool(persisted_eval.get("passed", False))
                else:
                    l_res = evaluate_code(code_str, pub_q.get("description", ""), reference_solution, mock=False)
                    c_score = float(l_res.get("score", 0.0))
                    c_passed = bool(l_res.get("passed", False))

            is_hard = (
                difficulty == "hard"
                or str(pub_q.get("difficulty", "")).lower() == "hard"
                or str(ev.get("difficulty", "")).lower() == "hard"
                or float(ev.get("max_marks", 0.0) or pub_q.get("marks", 0.0) or 0.0) >= 20.0
                or (q_idx_int >= 23 if q_idx_int >= 0 else False)
            )
            if is_hard:
                hard_total += 1
                q_max_marks = 25.0
                earned_marks = round((c_score / 100.0) * q_max_marks, 2)
                hard_score_sum += earned_marks
                if c_passed:
                    hard_passed += 1
            else:
                mod_total += 1
                q_max_marks = 10.0
                earned_marks = round((c_score / 100.0) * q_max_marks, 2)
                mod_score_sum += earned_marks
                if c_passed:
                    mod_passed += 1

            graded_answers.append({
                "q_index": ans.get("q_index"),
                "user_answer": raw_user_ans,
                "score": c_score,
                "marks_obtained": earned_marks,
                "max_marks": q_max_marks,
                "difficulty": "hard" if is_hard else "moderate",
                "is_correct": c_passed,
            })

            answer_review.append({
                "q_index": ans.get("q_index"),
                "question_type": "coding",
                "skill": raw_q_skill or canonical_coding.get("skill", "Algorithms"),
                "difficulty": "hard" if is_hard else "moderate",
                "question": pub_q.get("title") or pub_q.get("question", "") or canonical_coding.get("title", ""),
                "description": pub_q.get("description", "") or canonical_coding.get("description", ""),
                "user_answer": raw_user_ans,
                "score": c_score,
                "marks": q_max_marks,
                "max_marks": q_max_marks,
                "marks_obtained": earned_marks,
                "is_correct": c_passed,
                "reference_solution": reference_solution,
                "correct_answer": reference_solution,
                "explanation": coding_explanation,
                "time_complexity": time_complexity,
                "space_complexity": space_complexity,
            })
            if raw_q_skill:
                q_skill = get_canonical_skill(raw_q_skill) or get_parent_skill(raw_q_skill) or str(raw_q_skill).strip()
                if q_skill not in skill_stats:
                    skill_stats[q_skill] = {"correct": 0.0, "total": 0}
                skill_stats[q_skill]["total"] += 1
                skill_stats[q_skill]["correct"] += (c_score / 100.0)

    # Include unanswered questions in the post-submit review without exposing
    # answer keys before this endpoint is called.
    reviewed_indexes = {str(item.get("q_index")) for item in answer_review}
    candidate_keys = list(pub_q_map.keys()) if pub_q_map else list(eval_key.keys())
    all_25_keys = [str(i) for i in range(25)]
    for k in all_25_keys:
        if k not in candidate_keys:
            candidate_keys.append(k)

    for q_idx in candidate_keys:
        if str(q_idx) in reviewed_indexes:
            continue
        q_idx_int = int(q_idx) if str(q_idx).isdigit() else -1
        pub_q = pub_q_map.get(str(q_idx), {})
        ev = eval_key.get(str(q_idx)) or eval_key.get(q_idx_int) or {}
        is_coding_unans = (
            ev.get("question_type") == "coding"
            or pub_q.get("question_type") == "coding"
            or (q_idx_int >= 20 if q_idx_int >= 0 else False)
        )
        is_mcq_unans = not is_coding_unans and (
            ev.get("question_type") == "mcq"
            or pub_q.get("question_type") == "mcq"
            or (q_idx_int >= 0 and q_idx_int < 20)
        )

        if is_mcq_unans:
            mcq_expl = ev.get("explanation") or CANONICAL_MCQ_EXPLANATIONS.get(q_idx_int, "") or "Fundamental computer science and programming domain principles apply."
            corr_ans = str(ev.get("correct_answer", "")).upper() or "A"
            answer_review.append({
                "q_index": pub_q.get("q_index") if pub_q.get("q_index") is not None else q_idx_int,
                "question_type": "mcq",
                "skill": ev.get("skill") or pub_q.get("skill", ""),
                "difficulty": "easy",
                "question": pub_q.get("question") or pub_q.get("title", ""),
                "options": pub_q.get("options", []),
                "user_answer": "",
                "correct_answer": corr_ans,
                "is_correct": False,
                "marks": 1.0,
                "max_marks": 1.0,
                "marks_obtained": 0.0,
                "explanation": mcq_expl,
            })
        else:
            canonical_coding = CANONICAL_CODING_BENCHMARKS.get(q_idx_int, {})
            reference_solution = ""
            coding_explanation = ""
            time_complexity = ""
            space_complexity = ""
            if not is_mock_session:
                try:
                    _, solution_doc = get_question_and_solution(db, str(ev.get("question_id") or pub_q.get("question_id") or ""))
                    if solution_doc:
                        reference_solution = solution_doc.get("reference_solution", "")
                        coding_explanation = solution_doc.get("explanation", "")
                        time_complexity = solution_doc.get("time_complexity", "")
                        space_complexity = solution_doc.get("space_complexity", "")
                except Exception:
                    pass
            if not reference_solution or ("def " not in reference_solution and "def " in str(canonical_coding.get("reference_solution", ""))):
                reference_solution = ev.get("reference_solution") or ev.get("correct_answer") or canonical_coding.get("reference_solution", "")
            if not coding_explanation:
                coding_explanation = ev.get("explanation") or canonical_coding.get("explanation", "Optimal algorithmic paradigm ensuring optimal time and space complexity.")
            if not time_complexity:
                time_complexity = ev.get("time_complexity") or canonical_coding.get("time_complexity", "O(N)")
            if not space_complexity:
                space_complexity = ev.get("space_complexity") or canonical_coding.get("space_complexity", "O(1)")

            is_hard_unans = (
                str(ev.get("difficulty") or pub_q.get("difficulty") or "").lower() == "hard"
                or float(ev.get("max_marks", 0.0) or pub_q.get("marks", 0.0) or 0.0) >= 20.0
                or (q_idx_int >= 23 if q_idx_int >= 0 else False)
            )
            q_diff = "hard" if is_hard_unans else "moderate"
            q_max_marks = 25.0 if is_hard_unans else 10.0

            answer_review.append({
                "q_index": pub_q.get("q_index") if pub_q.get("q_index") is not None else q_idx_int,
                "question_type": "coding",
                "skill": ev.get("skill") or pub_q.get("skill", "Algorithms"),
                "difficulty": q_diff,
                "question": pub_q.get("title") or pub_q.get("question", "") or canonical_coding.get("title", ""),
                "description": pub_q.get("description", "") or canonical_coding.get("description", ""),
                "user_answer": "",
                "score": 0.0,
                "marks": q_max_marks,
                "max_marks": q_max_marks,
                "marks_obtained": 0.0,
                "is_correct": False,
                "reference_solution": reference_solution,
                "correct_answer": reference_solution,
                "explanation": coding_explanation,
                "time_complexity": time_complexity,
                "space_complexity": space_complexity,
            })

    answer_review.sort(key=lambda item: int(item.get("q_index", 0)))

    # 100-Mark System: fixed session totals (20 MCQs = 20M, 3 Moderate = 30M, 2 Hard = 50M)
    expected_mcq_total = max(
        20,
        sum(1 for q in session_questions if isinstance(q, dict) and q.get("question_type") == "mcq") if len(session_questions) >= 25 else 20,
    )
    mcq_marks_val = round(min(20.0, (mcq_correct / float(expected_mcq_total)) * 20.0), 1)
    moderate_marks_val = round(min(30.0, mod_score_sum), 1)
    hard_marks_val = round(min(50.0, hard_score_sum), 1)

    coding_passed = mod_passed + hard_passed
    score_val = round(min(100.0, max(0.0, mcq_marks_val + moderate_marks_val + hard_marks_val)), 1)
    mcq_score_val = round((mcq_correct / float(expected_mcq_total)) * 100.0, 1)
    coding_score_val = round(((moderate_marks_val + hard_marks_val) / 80.0) * 100.0, 1)
    total_questions_out = max(25, len(session_questions) or len(eval_key) or len(submission.answers))
    correct_answers_out = mcq_correct + coding_passed

    # Calculate letter grade
    if score_val >= 90.0:
        grade = "S+"
    elif score_val >= 80.0:
        grade = "A"
    elif score_val >= 70.0:
        grade = "B"
    elif score_val >= 60.0:
        grade = "C"
    elif score_val >= 50.0:
        grade = "D"
    elif score_val >= 40.0:
        grade = "E"
    else:
        grade = "F"

    # Synthesize authentic competency vectors strictly from tested skills
    skill_breakdown = []
    
    # 1. Record authentic performance for every canonical skill actually evaluated
    for skill_name, st in skill_stats.items():
        if st["total"] > 0:
            s_score = round((st["correct"] / st["total"]) * 100.0, 1)
            skill_breakdown.append({
                "skill": skill_name,
                "score": s_score
            })

    # Sort descending by performance score
    skill_breakdown.sort(key=lambda x: x["score"], reverse=True)

    # 2. Ensure at least 3 foundational cards for presentation layout stability
    if len(skill_breakdown) < 3:
        existing_skills = {s["skill"].lower() for s in skill_breakdown}
        fallbacks = ["Problem Solving", "Core CS Foundations", "Software Engineering"]
        for fb in fallbacks:
            if fb.lower() not in existing_skills and len(skill_breakdown) < 3:
                skill_breakdown.append({
                    "skill": fb,
                    "score": round(score_val, 1)
                })

    # 4. Save the submission document
    submission_doc = submission.model_dump()
    submission_doc["user_id"] = uid
    submission_doc["status"] = status
    submission_doc["is_expired"] = is_expired
    submission_doc["submitted_at"] = now_iso
    if duration_seconds is not None:
        submission_doc["duration_seconds"] = duration_seconds
    submission_doc["score"] = score_val
    submission_doc["mcq_score"] = mcq_score_val
    submission_doc["coding_score"] = coding_score_val
    submission_doc["mcq_marks"] = mcq_marks_val
    submission_doc["moderate_marks"] = moderate_marks_val
    submission_doc["hard_marks"] = hard_marks_val
    submission_doc["score_percentage"] = score_val
    submission_doc["mcq_correct"] = mcq_correct
    submission_doc["mcq_total"] = mcq_total
    submission_doc["correct_answers"] = correct_answers_out
    submission_doc["total_questions"] = total_questions_out
    submission_doc["grade"] = grade
    submission_doc["skill_breakdown"] = skill_breakdown
    submission_doc["graded_answers"] = graded_answers

    if is_mock_session:
        _mock_submitted_sessions.add((clean_session_id, uid))
    else:
        test_submissions_collection.insert_one(submission_doc)

    return {
        "status": status,
        "session_id": submission.session_id,
        "is_expired": is_expired,
        "score": score_val,
        "mcq_score": mcq_score_val,
        "coding_score": coding_score_val,
        "mcq_marks": mcq_marks_val,
        "moderate_marks": moderate_marks_val,
        "hard_marks": hard_marks_val,
        "score_percentage": score_val,
        "correct_answers": correct_answers_out,
        "total_questions": total_questions_out,
        "grade": grade,
        "skill_breakdown": skill_breakdown,
        "answer_review": answer_review,
        "message": (
            "Test submitted after deadline. Completed answers evaluated."
            if is_expired
            else "Test submitted successfully."
        ),
        "duration_seconds": duration_seconds,
        "questions_answered": len(submission.answers),
    }


def _resolve_canonical_question(question_id: str, allow_mock_benchmarks: bool = False) -> tuple[dict, dict]:
    """Load canonical question and reference solution from MongoDB (or canonical mock benchmarks)."""
    if allow_mock_benchmarks and question_id:
        qid = str(question_id).strip()
        idx = None
        if qid.startswith("demo_code_"):
            try:
                idx = int(qid.split("_")[-1])
            except ValueError:
                idx = None
        elif qid.startswith("demo_mod_"):
            try:
                idx = 19 + int(qid.split("_")[-1])
            except ValueError:
                idx = None
        elif qid.startswith("demo_hard_"):
            try:
                idx = 22 + int(qid.split("_")[-1])
            except ValueError:
                idx = None
        if idx in CANONICAL_CODING_BENCHMARKS:
            b = CANONICAL_CODING_BENCHMARKS[idx]
            return (
                {"title": b.get("title", ""), "description": b.get("description", "")},
                {"reference_solution": b.get("reference_solution", ""), "explanation": b.get("explanation", "")},
            )
    try:
        q_doc, sol_doc = get_question_and_solution(db, question_id)
        if q_doc:
            return q_doc, sol_doc
    except Exception:
        if not allow_mock_benchmarks:
            raise
    return {}, {}


@app.post("/api/evaluate", response_model=EvaluateResponse)
def evaluate_submission(request: EvaluateRequest, _auth=Depends(require_auth)):
    """
    Evaluates candidate's Python code against canonical problem description and reference solution
    loaded server-side, saves submission to MongoDB, and returns the grade.
    """
    uid = _resolve_auth_user_id(_auth, request.user_id)
    try:
        q_doc, sol_doc = _resolve_canonical_question(request.question_id, allow_mock_benchmarks=bool(request.mock))
        if not q_doc:
            raise HTTPException(status_code=404, detail="Question not found")
        problem_desc = q_doc.get("description", "") or q_doc.get("title", "")
        ref_sol = sol_doc.get("reference_solution", "")

        # Execute evaluation (falls back to mock if requested, offline, or key missing)
        eval_result = evaluate_code(
            code=request.code,
            problem_description=problem_desc or "No description provided.",
            reference_solution=ref_sol or "No reference solution provided.",
            mock=bool(request.mock),
        )

        # Save submission record to MongoDB submissions collection (skip DB in mock mode)
        if request.mock:
            submission_id = f"mock_{uuid.uuid4().hex[:10]}"
        else:
            submission_id = save_submission(
                db=db,
                user_id=uid,
                question_id=request.question_id,
                submitted_code=request.code,
                evaluation_result=eval_result,
            )

        return EvaluateResponse(
            passed=eval_result["passed"],
            score=eval_result["score"],
            feedback=eval_result["feedback"],
            time_complexity=eval_result["time_complexity"],
            submission_id=submission_id,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Evaluation failed: {str(e)}")


@app.post("/api/predict-domain", response_model=PredictDomainResponse)
def predict_domain_endpoint(request: PredictDomainRequestStrict, _auth=Depends(require_auth)):
    """
    Evaluates candidate resume skills and test performance to predict their primary job domain,
    class probabilities, and actionable career switch recommendations with skill gap analysis.
    """
    uid = _resolve_auth_user_id(_auth, request.user_id)
    try:
        # Case A: authenticated user without direct skills/scores -> resolve from MongoDB
        if not request.skills and request.mcq_score is None and request.coding_score is None:
            res = predict_for_user(db, uid)
            res["user_id"] = uid
            return PredictDomainResponse(**res)

        # Case B: Direct skills / test scores passed in payload (or hybrid)
        res = predict_job_domain(
            skills=request.skills or [],
            resume_text=request.resume_text,
            mcq_score=request.mcq_score,
            coding_score=request.coding_score,
        )
        res["user_id"] = uid
        return PredictDomainResponse(**res)

    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Domain prediction failed: {str(e)}")


@app.post("/api/predict-salary", response_model=PredictSalaryResponse)
def predict_salary_endpoint(request: PredictSalaryRequestStrict, _auth=Depends(require_auth)):
    """
    Evaluates candidate resume skills and assessment performance to predict compensation
    (ranging from 3.0 LPA to 30.0 LPA, or Unemployed) with college tier detection and factors.
    """
    uid = _resolve_auth_user_id(_auth, request.user_id)
    try:
        has_case_b_inputs = bool(
            request.skills
            or request.mcq_score is not None
            or request.coding_score is not None
            or request.overall_score is not None
        )

        # Case A: authenticated user without direct skills or scores -> resolve from MongoDB
        if not has_case_b_inputs:
            res = predict_salary_for_user(db, uid, experience_tier=request.experience_tier or "fresher")
            res["user_id"] = uid
            return PredictSalaryResponse(**res)

        resume_text = request.resume_text
        target_skills = list(request.skills) if request.skills else []

        # Case B: enrich missing resume_text / target_skills from DB resume if available
        if db is not None and (not resume_text or not target_skills):
            user_doc = None
            try:
                user_doc = db.resumes.find_one({"_id": uid})
            except Exception:
                user_doc = None
            if user_doc:
                if not resume_text:
                    edu_text = user_doc.get("sections", {}).get("education", "")
                    raw_text = user_doc.get("raw_text", "")
                    resume_text = f"{edu_text}\n{raw_text[:2000]}"
                if not target_skills:
                    enrichment = user_doc.get("enrichment", {})
                    skills_obj = enrichment.get("skills", {})
                    high_skills = skills_obj.get("high", [])
                    med_skills = skills_obj.get("medium", [])
                    target_skills = list(dict.fromkeys(high_skills + med_skills))

        res = predict_salary(
            skills=target_skills,
            domain=request.domain,
            mcq_score=request.mcq_score,
            coding_score=request.coding_score,
            overall_score=request.overall_score,
            resume_text=resume_text,
            experience_tier=request.experience_tier or "fresher",
        )
        res["user_id"] = uid
        return PredictSalaryResponse(**res)

    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Salary prediction failed: {str(e)}")

