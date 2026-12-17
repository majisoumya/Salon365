"""Centralized L1 + Upstash Redis HTTP/REST Cache with Safe Fallback & Metrics.

Designed for Vercel serverless execution:
- L1 in-memory TTLCache absorbs repeat hits within a warm function instance (<0.1ms).
- L2 Upstash Redis HTTP/REST cache shares cached read-heavy payloads across all Vercel
  function instances and cold starts without persistent TCP socket overhead.
- Versioned namespace keys (O(1) INCR invalidation) avoid unsafe KEYS/SCAN sweeps.
- Automatic graceful fallback to L1/PostgreSQL if Upstash Redis is unconfigured or down.
"""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
import importlib
import json
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_request_cache_status: ContextVar[str] = ContextVar("request_cache_status", default="BYPASS")


def get_request_cache_status() -> str:
    return _request_cache_status.get()


def reset_request_cache_status() -> None:
    _request_cache_status.set("BYPASS")


class TTLCache:
    """Bounded in-memory L1 key-value store with per-entry expiration timestamps."""

    def __init__(self, max_entries: int = 4096):
        self._store: Dict[str, Tuple[float, Any]] = {}
        self._max_entries = max_entries

    def get(self, key: str) -> Tuple[bool, Any]:
        entry = self._store.get(key)
        if entry is None:
            return False, None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            return False, None
        return True, value

    def get_stale(self, key: str) -> Tuple[bool, Any]:
        """Returns cached value even if expired, for transient DB/DNS fallback."""
        entry = self._store.get(key)
        if entry is None:
            return False, None
        return True, entry[1]

    def set(self, key: str, value: Any, ttl_seconds: float) -> Any:
        if ttl_seconds <= 0:
            return value
        if len(self._store) >= self._max_entries:
            self._prune()
        self._store[key] = (time.monotonic() + ttl_seconds, value)
        return value

    def delete(self, key: str) -> None:
        self._store.pop(key, None)

    def invalidate_prefix(self, prefix: str) -> int:
        keys = [k for k in self._store.keys() if k.startswith(prefix)]
        for k in keys:
            self._store.pop(k, None)
        return len(keys)

    def clear(self) -> None:
        self._store.clear()

    def _prune(self) -> None:
        now = time.monotonic()
        expired = [k for k, (exp, _) in self._store.items() if now >= exp]
        for k in expired:
            self._store.pop(k, None)
        if len(self._store) >= self._max_entries:
            for k in list(self._store.keys())[: max(1, self._max_entries // 4)]:
                self._store.pop(k, None)


def _encode_cache_value(val: Any) -> Optional[str]:
    """Serializes JSON primitives, Pydantic BaseModels, or lists of BaseModels."""
    try:
        if isinstance(val, BaseModel):
            return json.dumps(
                {
                    "__pydantic__": f"{type(val).__module__}.{type(val).__qualname__}",
                    "data": val.model_dump(mode="json"),
                }
            )
        if isinstance(val, list) and val and all(isinstance(x, BaseModel) for x in val):
            first = val[0]
            return json.dumps(
                {
                    "__pydantic_list__": f"{type(first).__module__}.{type(first).__qualname__}",
                    "data": [x.model_dump(mode="json") for x in val],
                }
            )
        return json.dumps({"__raw__": val}, default=str)
    except Exception:
        return None


def _resolve_model_cls(qualpath: str) -> Optional[type[BaseModel]]:
    try:
        mod_name, cls_name = qualpath.rsplit(".", 1)
        mod = importlib.import_module(mod_name)
        cls = getattr(mod, cls_name, None)
        if isinstance(cls, type) and issubclass(cls, BaseModel):
            return cls
    except Exception:
        return None
    return None


def _decode_cache_value(raw_json: str) -> Tuple[bool, Any]:
    try:
        payload = json.loads(raw_json)
        if not isinstance(payload, dict):
            return False, None
        if "__raw__" in payload:
            return True, payload["__raw__"]
        if "__pydantic__" in payload:
            cls = _resolve_model_cls(payload["__pydantic__"])
            if cls is not None:
                return True, cls.model_validate(payload["data"])
            return False, None
        if "__pydantic_list__" in payload:
            cls = _resolve_model_cls(payload["__pydantic_list__"])
            if cls is not None:
                return True, [cls.model_validate(item) for item in payload["data"]]
            return False, None
        return False, None
    except Exception:
        return False, None


class UpstashRestCache:
    """Serverless-safe Upstash Redis HTTP/REST client with namespace versioning & metrics."""

    def __init__(self) -> None:
        self._client: Optional[httpx.AsyncClient] = None
        self._ns_ver_cache: Dict[str, Tuple[float, str]] = {}
        self.metrics: Dict[str, Any] = {
            "hits": 0,
            "l1_hits": 0,
            "l2_hits": 0,
            "misses": 0,
            "errors": 0,
            "invalidations": 0,
            "last_error": None,
        }

    def _credentials(self) -> Tuple[str, str, str, bool]:
        settings = get_settings()
        url = (settings.UPSTASH_REDIS_REST_URL or settings.KV_REST_API_URL or "").strip().rstrip("/")
        token = (settings.UPSTASH_REDIS_REST_TOKEN or settings.KV_REST_API_TOKEN or "").strip()
        prefix = (settings.CACHE_KEY_PREFIX or "salon360:v1").strip()
        enabled = bool(settings.CACHE_ENABLED and url and token)
        return url, token, prefix, enabled

    def is_enabled(self) -> bool:
        return self._credentials()[3]

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=1.5,
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
        return self._client

    async def _pipeline(self, commands: List[List[Any]]) -> Optional[List[Any]]:
        url, token, _, enabled = self._credentials()
        if not enabled:
            return None
        try:
            client = self._get_client()
            resp = await client.post(
                f"{url}/pipeline",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json=commands,
            )
            if resp.status_code >= 400:
                self.metrics["errors"] += 1
                self.metrics["last_error"] = f"HTTP {resp.status_code}"
                return None
            return resp.json()
        except Exception as exc:
            self.metrics["errors"] += 1
            self.metrics["last_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
            logger.warning("Upstash Redis unavailable, falling back to DB: %s", exc)
            return None

    @staticmethod
    def _ns_name(key: str) -> str:
        return key.split(":", 1)[0] + ":" if ":" in key else "global:"

    async def _get_ns_version(self, prefix: str, ns: str) -> Optional[str]:
        ns_key = f"{prefix}:ns:{ns}"
        cached = self._ns_ver_cache.get(ns_key)
        now = time.monotonic()
        if cached and now < cached[0]:
            return cached[1]
        res = await self._pipeline([["GET", ns_key]])
        if not res or not isinstance(res, list):
            return None
        ver = str((res[0] or {}).get("result") or "1")
        self._ns_ver_cache[ns_key] = (now + 2.0, ver)
        return ver

    async def get_versioned(self, key: str) -> Tuple[bool, Any, Optional[str]]:
        _, _, prefix, enabled = self._credentials()
        if not enabled:
            return False, None, None
        ns = self._ns_name(key)
        ver = await self._get_ns_version(prefix, ns)
        if ver is None:
            return False, None, None
        full_key = f"{prefix}:{ns}v{ver}:{key}"
        val_res = await self._pipeline([["GET", full_key]])
        if not val_res or not isinstance(val_res, list):
            return False, None, full_key
        raw = (val_res[0] or {}).get("result")
        if not raw or not isinstance(raw, str):
            return False, None, full_key
        ok, decoded = _decode_cache_value(raw)
        if not ok:
            return False, None, full_key
        return True, decoded, full_key

    async def set_versioned(self, key: str, value: Any, ttl_seconds: float, full_key: Optional[str] = None) -> None:
        _, _, prefix, enabled = self._credentials()
        if not enabled or ttl_seconds <= 0:
            return
        encoded = _encode_cache_value(value)
        if encoded is None:
            return
        if full_key is None:
            ns = self._ns_name(key)
            ver = await self._get_ns_version(prefix, ns) or "1"
            full_key = f"{prefix}:{ns}v{ver}:{key}"
        await self._pipeline([["SET", full_key, encoded, "EX", max(1, int(ttl_seconds))]])

    async def invalidate_prefixes(self, prefixes: Tuple[str, ...]) -> None:
        _, _, prefix, enabled = self._credentials()
        if not enabled or not prefixes:
            return
        namespaces = sorted({self._ns_name(p) for p in prefixes})
        for ns in namespaces:
            self._ns_ver_cache.pop(f"{prefix}:ns:{ns}", None)
        cmds = [["INCR", f"{prefix}:ns:{ns}"] for ns in namespaces]
        await self._pipeline(cmds)


app_cache = TTLCache(max_entries=4096)
upstash_cache = UpstashRestCache()
_in_flight_loads: Dict[str, asyncio.Task] = {}


def get_cache_metrics() -> Dict[str, Any]:
    hits = upstash_cache.metrics["hits"]
    misses = upstash_cache.metrics["misses"]
    total = hits + misses
    return {
        "redis_enabled": upstash_cache.is_enabled(),
        "hit_rate_pct": round((hits / total) * 100, 2) if total > 0 else 0.0,
        **upstash_cache.metrics,
    }


def is_cacheable_db(db: Any) -> bool:
    """
    Only cache when backed by a real SQLAlchemy AsyncSession bound to an engine.
    Test suites using AsyncMock / MagicMock bypass the global cache cleanly so
    isolated unit tests never interfere with each other.
    """
    return type(db) is AsyncSession and getattr(db, "bind", None) is not None


async def cached_fetch(
    db: Any,
    key: str,
    ttl_seconds: float,
    loader: Callable[[], Any],
) -> Any:
    if not is_cacheable_db(db):
        return await loader()

    hit, val = app_cache.get(key)
    if hit:
        upstash_cache.metrics["hits"] += 1
        upstash_cache.metrics["l1_hits"] += 1
        _request_cache_status.set("HIT")
        return val

    l2_hit, l2_val, full_key = await upstash_cache.get_versioned(key)
    if l2_hit:
        app_cache.set(key, l2_val, ttl_seconds=min(ttl_seconds, 15.0))
        upstash_cache.metrics["hits"] += 1
        upstash_cache.metrics["l2_hits"] += 1
        _request_cache_status.set("HIT")
        return l2_val

    upstash_cache.metrics["misses"] += 1
    _request_cache_status.set("MISS")

    existing_task = _in_flight_loads.get(key)
    if existing_task is not None and not existing_task.done():
        return await asyncio.shield(existing_task)

    async def _run() -> Any:
        try:
            val = await loader()
            app_cache.set(key, val, ttl_seconds=ttl_seconds)
            await upstash_cache.set_versioned(key, val, ttl_seconds=ttl_seconds, full_key=full_key)
            return val
        except (OSError, SQLAlchemyError) as exc:
            stale_hit, stale_val = app_cache.get_stale(key)
            if stale_hit:
                logger.warning("Serving stale cache for %s due to transient DB error: %s", key, exc)
                return stale_val
            raise
        finally:
            _in_flight_loads.pop(key, None)

    task = asyncio.create_task(_run())
    _in_flight_loads[key] = task
    return await asyncio.shield(task)


async def commit_and_invalidate(db: Any, *prefixes: str) -> None:
    """Commits the current transaction and clears affected L1 + Upstash Redis namespaces."""
    await db.commit()
    for p in prefixes:
        app_cache.invalidate_prefix(p)
    upstash_cache.metrics["invalidations"] += len(prefixes)
    await upstash_cache.invalidate_prefixes(prefixes)


def user_scope_key(user: Any) -> str:
    """Builds a deterministic branch-access scope key so cached admin reads never cross branch scopes."""
    if user is None:
        return "anon"
    if getattr(user, "is_owner", False) or "*" in (getattr(user, "permissions", None) or []):
        return "owner"
    roles = getattr(user, "roles", None) or []
    if any(getattr(r, "branch_id", None) is None for r in roles):
        return "org"
    branch_ids = sorted({str(r.branch_id) for r in roles if getattr(r, "branch_id", None) is not None})
    return ",".join(branch_ids) or "none"
