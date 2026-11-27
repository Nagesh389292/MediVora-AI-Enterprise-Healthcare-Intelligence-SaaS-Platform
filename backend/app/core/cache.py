"""Bounded, tenant-aware in-memory TTL cache for safe read-heavy metadata."""
from __future__ import annotations

import time
from collections import OrderedDict
from threading import RLock
from typing import Any, Optional, Tuple


class BoundedTenantCache:
    """LRU + TTL cache whose keys are strictly scoped by (namespace, organization_id, ...)."""

    def __init__(self, max_entries: int = 512, default_ttl_seconds: float = 30.0) -> None:
        self._max_entries = max(1, max_entries)
        self._default_ttl = max(0.1, default_ttl_seconds)
        self._store: OrderedDict[Tuple[Any, ...], Tuple[float, Any]] = OrderedDict()
        self._lock = RLock()

    @staticmethod
    def _make_key(namespace: str, organization_id: str, *parts: Any) -> Tuple[Any, ...]:
        if not organization_id:
            raise ValueError("organization_id is required for tenant-scoped cache keys")
        return (namespace, str(organization_id), *parts)

    def get(self, namespace: str, organization_id: str, *parts: Any) -> Optional[Any]:
        key = self._make_key(namespace, organization_id, *parts)
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now >= expires_at:
                self._store.pop(key, None)
                return None
            self._store.move_to_end(key)
            return value

    def set(
        self,
        namespace: str,
        organization_id: str,
        value: Any,
        *parts: Any,
        ttl_seconds: Optional[float] = None,
    ) -> None:
        key = self._make_key(namespace, organization_id, *parts)
        ttl = self._default_ttl if ttl_seconds is None else max(0.1, ttl_seconds)
        expires_at = time.monotonic() + ttl
        with self._lock:
            self._store[key] = (expires_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def invalidate(self, namespace: str, organization_id: str, *parts: Any) -> None:
        key = self._make_key(namespace, organization_id, *parts)
        with self._lock:
            self._store.pop(key, None)

    def invalidate_namespace(self, namespace: str, organization_id: str) -> None:
        org = str(organization_id)
        with self._lock:
            keys = [k for k in self._store if len(k) >= 2 and k[0] == namespace and k[1] == org]
            for k in keys:
                self._store.pop(k, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


tenant_cache = BoundedTenantCache(max_entries=512, default_ttl_seconds=30.0)
