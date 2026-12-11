"""Shared pytest fixtures, offline in-memory MongoDB double, and real OTP auth helpers."""

import copy
import os
import random
import re
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pytest
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

ROOT = Path(__file__).resolve().parents[1]
ML_SERVICES = ROOT / "ml-services"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ML_SERVICES) not in sys.path:
    sys.path.insert(0, str(ML_SERVICES))

os.environ["DISABLE_AUTH_FOR_TESTS"] = "0"
os.environ["AUTH_EMAIL_PROVIDER"] = "console"
os.environ["ALLOW_DEV_OTP_PREVIEW"] = "1"
os.environ["AUTH_COOKIE_SECURE"] = "0"
os.environ["FAST_MOCK_MCQ"] = "1"


def _get_nested(doc: Any, dotted_key: str) -> tuple[bool, Any]:
    cur = doc
    for part in dotted_key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _set_nested(doc: dict[str, Any], dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    cur = doc
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = copy.deepcopy(value)


def _normalize_cmp(a: Any, b: Any) -> tuple[Any, Any]:
    if isinstance(a, datetime) and isinstance(b, datetime):
        aa = a if a.tzinfo else a.replace(tzinfo=timezone.utc)
        bb = b if b.tzinfo else b.replace(tzinfo=timezone.utc)
        return aa, bb
    return a, b


def _match_field(doc: dict[str, Any], key: str, cond: Any) -> bool:
    exists, val = _get_nested(doc, key)
    if isinstance(cond, dict) and any(k.startswith("$") for k in cond):
        for op, expected in cond.items():
            if op == "$exists":
                if bool(expected) != exists:
                    return False
            elif op == "$eq":
                if not exists or val != expected:
                    return False
            elif op == "$ne":
                if exists and val == expected:
                    return False
            elif op == "$in":
                if not exists or val not in expected:
                    return False
            elif op == "$nin":
                if exists and val in expected:
                    return False
            elif op == "$gt":
                if not exists or val is None:
                    return False
                a, b = _normalize_cmp(val, expected)
                if not (a > b):
                    return False
            elif op == "$gte":
                if not exists or val is None:
                    return False
                a, b = _normalize_cmp(val, expected)
                if not (a >= b):
                    return False
            elif op == "$lt":
                if not exists or val is None:
                    return False
                a, b = _normalize_cmp(val, expected)
                if not (a < b):
                    return False
            elif op == "$lte":
                if not exists or val is None:
                    return False
                a, b = _normalize_cmp(val, expected)
                if not (a <= b):
                    return False
            elif op == "$regex":
                if not exists or not isinstance(val, str):
                    return False
                flags = re.IGNORECASE if "i" in str(cond.get("$options", "")) else 0
                if not re.search(expected, val, flags):
                    return False
            elif op == "$options":
                continue
            else:
                return False
        return True
    return exists and val == cond


def _matches_filter(doc: dict[str, Any], query: Optional[dict[str, Any]]) -> bool:
    if not query:
        return True
    for k, v in query.items():
        if k == "$or":
            if not any(_matches_filter(doc, sub) for sub in v):
                return False
        elif k == "$and":
            if not all(_matches_filter(doc, sub) for sub in v):
                return False
        elif not _match_field(doc, k, v):
            return False
    return True


class _InsertOneResult:
    def __init__(self, inserted_id: Any) -> None:
        self.inserted_id = inserted_id


class _InsertManyResult:
    def __init__(self, inserted_ids: list[Any]) -> None:
        self.inserted_ids = inserted_ids


class _UpdateResult:
    def __init__(self, matched_count: int, modified_count: int, upserted_id: Any = None) -> None:
        self.matched_count = matched_count
        self.modified_count = modified_count
        self.upserted_id = upserted_id


class _DeleteResult:
    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


class InMemoryCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, key_or_list: Any, direction: int = 1) -> "InMemoryCursor":
        pairs = key_or_list if isinstance(key_or_list, list) else [(key_or_list, direction)]

        def _sort_key(key: str):
            def _extract(doc: dict[str, Any]):
                found, val = _get_nested(doc, key)
                if not found or val is None:
                    return (0, 0, "")
                if isinstance(val, (int, float)):
                    return (1, float(val), "")
                return (2, 0, str(val))

            return _extract

        for key, dir_val in reversed(pairs):
            self._docs.sort(key=_sort_key(key), reverse=(dir_val == -1))
        return self

    def limit(self, n: int) -> "InMemoryCursor":
        self._docs = self._docs[: max(0, int(n))]
        return self

    def __iter__(self):
        return iter(self._docs)

    def __len__(self) -> int:
        return len(self._docs)


class InMemoryCollection:
    """Thread-safe offline MongoDB collection double."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._lock = threading.RLock()
        self._docs: list[dict[str, Any]] = []
        self._unique_indexes: list[tuple[str, ...]] = []

    def create_index(self, keys: Any, unique: bool = False, **kwargs: Any) -> str:
        with self._lock:
            pairs = keys if isinstance(keys, list) else [(keys, 1)]
            key_names = tuple(k for k, _ in pairs)
            if unique and key_names not in self._unique_indexes:
                self._unique_indexes.append(key_names)
            return kwargs.get("name") or "_".join(key_names)

    def _check_unique(self, candidate: dict[str, Any], ignore_idx: Optional[int] = None) -> None:
        for ukeys in self._unique_indexes:
            sig = tuple(_get_nested(candidate, k)[1] for k in ukeys)
            if any(v is None for v in sig):
                continue
            for idx, existing in enumerate(self._docs):
                if idx == ignore_idx:
                    continue
                if tuple(_get_nested(existing, k)[1] for k in ukeys) == sig:
                    raise DuplicateKeyError(f"E11000 duplicate key on {self.name}{ukeys}")
        cid = candidate.get("_id")
        if cid is not None:
            for idx, existing in enumerate(self._docs):
                if idx != ignore_idx and existing.get("_id") == cid:
                    raise DuplicateKeyError(f"E11000 duplicate _id on {self.name}")

    def _apply_update(self, doc: dict[str, Any], update: dict[str, Any]) -> None:
        if "$set" in update:
            for k, v in update["$set"].items():
                _set_nested(doc, k, v)
        if "$inc" in update:
            for k, v in update["$inc"].items():
                _, cur = _get_nested(doc, k)
                _set_nested(doc, k, (cur or 0) + v)

    def _project(self, doc: dict[str, Any], projection: Optional[dict[str, Any]]) -> dict[str, Any]:
        out = copy.deepcopy(doc)
        if not projection:
            return out
        includes = [k for k, v in projection.items() if v and k != "_id"]
        if includes:
            res = {k: out[k] for k in includes if k in out}
            if projection.get("_id", 1) and "_id" in out:
                res["_id"] = out["_id"]
            return res
        for k, v in projection.items():
            if not v:
                out.pop(k, None)
        return out

    def insert_one(self, doc: dict[str, Any]) -> _InsertOneResult:
        with self._lock:
            item = copy.deepcopy(doc)
            if "_id" not in item:
                item["_id"] = ObjectId()
            self._check_unique(item)
            self._docs.append(item)
            return _InsertOneResult(item["_id"])

    def insert_many(self, docs: list[dict[str, Any]], ordered: bool = True) -> _InsertManyResult:
        if not docs:
            raise ValueError("documents must be a non-empty list")
        ids = []
        with self._lock:
            for doc in docs:
                res = self.insert_one(doc)
                ids.append(res.inserted_id)
        return _InsertManyResult(ids)

    def find(
        self, filter_dict: Optional[dict[str, Any]] = None, projection: Optional[dict[str, Any]] = None
    ) -> InMemoryCursor:
        with self._lock:
            matched = [
                self._project(d, projection) for d in self._docs if _matches_filter(d, filter_dict)
            ]
            return InMemoryCursor(matched)

    def find_one(
        self,
        filter_dict: Optional[dict[str, Any]] = None,
        projection: Optional[dict[str, Any]] = None,
        sort: Optional[list[tuple[str, int]]] = None,
    ) -> Optional[dict[str, Any]]:
        if isinstance(projection, list) and sort is None:
            sort = projection
            projection = None
        cursor = self.find(filter_dict, projection)
        if sort:
            cursor.sort(sort)
        docs = list(cursor)
        return docs[0] if docs else None

    def update_one(
        self, filter_dict: dict[str, Any], update: dict[str, Any], upsert: bool = False
    ) -> _UpdateResult:
        with self._lock:
            for idx, d in enumerate(self._docs):
                if _matches_filter(d, filter_dict):
                    updated = copy.deepcopy(d)
                    self._apply_update(updated, update)
                    self._check_unique(updated, ignore_idx=idx)
                    self._docs[idx] = updated
                    return _UpdateResult(1, 1)
            if upsert:
                new_doc = {
                    k: copy.deepcopy(v)
                    for k, v in filter_dict.items()
                    if not k.startswith("$") and not isinstance(v, dict)
                }
                self._apply_update(new_doc, update)
                if "_id" not in new_doc:
                    new_doc["_id"] = ObjectId()
                self._check_unique(new_doc)
                self._docs.append(new_doc)
                return _UpdateResult(0, 0, upserted_id=new_doc["_id"])
            return _UpdateResult(0, 0)

    def update_many(self, filter_dict: dict[str, Any], update: dict[str, Any]) -> _UpdateResult:
        with self._lock:
            matched = 0
            for idx, d in enumerate(self._docs):
                if _matches_filter(d, filter_dict):
                    updated = copy.deepcopy(d)
                    self._apply_update(updated, update)
                    self._check_unique(updated, ignore_idx=idx)
                    self._docs[idx] = updated
                    matched += 1
            return _UpdateResult(matched, matched)

    def find_one_and_update(
        self,
        filter_dict: dict[str, Any],
        update: dict[str, Any],
        sort: Optional[list[tuple[str, int]]] = None,
        upsert: bool = False,
        return_document: Any = ReturnDocument.BEFORE,
    ) -> Optional[dict[str, Any]]:
        with self._lock:
            matches = [(idx, d) for idx, d in enumerate(self._docs) if _matches_filter(d, filter_dict)]
            if matches:
                if sort:
                    for key, direction in reversed(sort):
                        matches.sort(
                            key=lambda pair: (_get_nested(pair[1], key)[1] is None, _get_nested(pair[1], key)[1] or ""),
                            reverse=(direction == -1),
                        )
                idx, orig = matches[0]
                before = copy.deepcopy(orig)
                after = copy.deepcopy(orig)
                self._apply_update(after, update)
                self._check_unique(after, ignore_idx=idx)
                self._docs[idx] = after
                return copy.deepcopy(after if return_document == ReturnDocument.AFTER else before)
            if upsert:
                new_doc = {
                    k: copy.deepcopy(v)
                    for k, v in filter_dict.items()
                    if not k.startswith("$") and not isinstance(v, dict)
                }
                self._apply_update(new_doc, update)
                if "_id" not in new_doc:
                    new_doc["_id"] = ObjectId()
                self._check_unique(new_doc)
                self._docs.append(new_doc)
                return copy.deepcopy(new_doc if return_document == ReturnDocument.AFTER else None)
            return None

    def delete_one(self, filter_dict: dict[str, Any]) -> _DeleteResult:
        with self._lock:
            for idx, d in enumerate(self._docs):
                if _matches_filter(d, filter_dict):
                    self._docs.pop(idx)
                    return _DeleteResult(1)
            return _DeleteResult(0)

    def delete_many(self, filter_dict: Optional[dict[str, Any]] = None) -> _DeleteResult:
        with self._lock:
            if not filter_dict:
                cnt = len(self._docs)
                self._docs.clear()
                return _DeleteResult(cnt)
            kept = [d for d in self._docs if not _matches_filter(d, filter_dict)]
            deleted = len(self._docs) - len(kept)
            self._docs = kept
            return _DeleteResult(deleted)

    def count_documents(self, filter_dict: Optional[dict[str, Any]] = None) -> int:
        with self._lock:
            if not filter_dict:
                return len(self._docs)
            return sum(1 for d in self._docs if _matches_filter(d, filter_dict))

    def distinct(self, field: str, filter_dict: Optional[dict[str, Any]] = None) -> list[Any]:
        with self._lock:
            vals = []
            seen = set()
            for d in self._docs:
                if _matches_filter(d, filter_dict):
                    exists, v = _get_nested(d, field)
                    if exists and v not in seen:
                        seen.add(v)
                        vals.append(copy.deepcopy(v))
            return vals

    def aggregate(self, pipeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            docs = [copy.deepcopy(d) for d in self._docs]
        for stage in pipeline:
            if "$match" in stage:
                docs = [d for d in docs if _matches_filter(d, stage["$match"])]
            elif "$sample" in stage:
                size = int(stage["$sample"].get("size", 1))
                docs = random.sample(docs, min(size, len(docs)))
        return docs


class InMemoryDatabase:
    """In-memory MongoDB database double."""

    def __init__(self, name: str = "resulistic_db") -> None:
        self.name = name
        self._collections: dict[str, InMemoryCollection] = {}
        self._lock = threading.RLock()

    def command(self, cmd: Any) -> dict[str, Any]:
        return {"ok": 1.0}

    def __getitem__(self, name: str) -> InMemoryCollection:
        with self._lock:
            if name not in self._collections:
                self._collections[name] = InMemoryCollection(name)
            return self._collections[name]

    def __getattr__(self, name: str) -> InMemoryCollection:
        if name.startswith("_"):
            raise AttributeError(name)
        return self[name]


def attach_offline_db(mem_db: Optional[InMemoryDatabase] = None) -> InMemoryDatabase:
    """Attach an offline InMemoryDatabase to main and reset transient auth/session caches."""
    import main

    db_obj = mem_db or InMemoryDatabase()
    main.db = db_obj
    main.resumes_collection = db_obj.resumes
    main.test_sessions_collection = db_obj.test_sessions
    main.test_submissions_collection = db_obj.test_submissions
    main.submissions_collection = db_obj.submissions
    main.auth_store.db = db_obj
    main.auth_store._mem_users.clear()
    main.auth_store._mem_sessions.clear()
    main.auth_store._mem_tokens.clear()
    main.auth_store._mem_limits.clear()
    main.auth_store._indexes_ensured = False
    main.auth_store._db_backoff_until = 0.0
    main._mock_sessions.clear()
    main._mock_submitted_sessions.clear()
    main._parsed_resumes.clear()
    main.auth_mailer.dev_preview_otps.clear()
    return db_obj


def authenticate_test_client(email: Optional[str] = None) -> tuple[Any, str, str]:
    """Authenticate a fresh FastAPI TestClient via real Email + OTP flow."""
    from fastapi.testclient import TestClient
    import main

    main.auth_store._mem_limits.clear()
    main.auth_store.db.rate_limits.delete_many({})
    target_email = email or f"user_{uuid.uuid4().hex[:8]}@example.com"
    client = TestClient(main.app)
    r = client.post("/api/auth/request-otp", json={"email": target_email})
    assert r.status_code == 200, f"request-otp failed: {r.status_code} {r.text}"
    otp = r.json()["dev_otp"]
    v = client.post("/api/auth/verify-otp", json={"email": target_email, "otp": otp})
    assert v.status_code == 200, f"verify-otp failed: {v.status_code} {v.text}"
    csrf = v.cookies.get("resulistic_csrf")
    uid = v.json()["user"]["user_id"]
    client.user_id = uid
    client.csrf_token = csrf
    client.csrf_headers = {"X-CSRF-Token": csrf}
    return client, uid, csrf


@pytest.fixture(scope="class", autouse=True)
def _offline_db_for_unit_and_security(request):
    """Automatically attach fast offline InMemoryDatabase unless live MongoDB is targeted."""
    if os.getenv("RUN_LIVE_TESTS", "0").strip() == "1":
        yield
        return
    if request.node.get_closest_marker("requires_mongo"):
        yield
        return
    if "main" in sys.modules:
        yield attach_offline_db()
    else:
        yield


@pytest.fixture
def offline_db():
    """Explicitly attach and return a fresh offline InMemoryDatabase."""
    return attach_offline_db()


@pytest.fixture
def make_auth_client():
    """Factory fixture returning authenticated (TestClient, user_id, csrf_token)."""
    return authenticate_test_client


@pytest.fixture
def otp_auth_client():
    """Authenticated TestClient with .user_id, .csrf_token, and .csrf_headers."""
    client, _, _ = authenticate_test_client()
    return client
