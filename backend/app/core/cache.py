"""Lightweight In-Memory TTL Cache with Safe Mock-DB Bypass and Targeted Invalidation.

Dramatically reduces remote PostgreSQL WAN round-trips for read-heavy,
slow-changing reference data (public branches, catalog, staff lists, settings,
staff RBAC profiles, and short-lived dashboard counters).
"""

import asyncio
import logging
import time
from typing import Any, Callable, Dict, Optional, Tuple
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class TTLCache:
    """Bounded in-memory key-value store with per-entry expiration timestamps."""

    def __init__(self, max_entries: int = 1024):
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
            # Evict oldest quarter
            for k in list(self._store.keys())[: max(1, self._max_entries // 4)]:
                self._store.pop(k, None)


app_cache = TTLCache(max_entries=4096)
_in_flight_loads: Dict[str, asyncio.Task] = {}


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
        return val

    existing_task = _in_flight_loads.get(key)
    if existing_task is not None and not existing_task.done():
        return await asyncio.shield(existing_task)

    async def _run() -> Any:
        try:
            val = await loader()
            app_cache.set(key, val, ttl_seconds=ttl_seconds)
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
    """Commits the current transaction and clears affected cache prefixes."""
    await db.commit()
    for p in prefixes:
        app_cache.invalidate_prefix(p)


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
