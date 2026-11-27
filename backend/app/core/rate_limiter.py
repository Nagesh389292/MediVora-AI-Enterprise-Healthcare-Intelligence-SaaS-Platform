"""
Sliding-window authentication rate limiter with optional Redis distributed store (Phase 6C Task 6C.4).
Uses Redis atomic INCR + EXPIRE / sliding keys when REDIS_PASSWORD / REDIS_HOST are configured
in production, and falls back gracefully to thread-safe InMemoryAuthRateLimiter for local/unit tests.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from typing import Any, Deque, Dict, Optional, Tuple

from app.core.config import settings

logger = logging.getLogger("medivora.rate_limiter")


class InMemoryAuthRateLimiter:
    """Thread-safe sliding-window rate limiter keyed by IP and (IP, account)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ip_requests: Dict[str, Deque[float]] = defaultdict(deque)
        self._failed_logins: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)

    @staticmethod
    def _prune(bucket: Deque[float], cutoff: float) -> None:
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

    def check_ip_burst(self, client_ip: str, max_requests: int, window_seconds: int) -> Tuple[bool, int]:
        """Check and record an auth request against per-IP sliding window limit."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._ip_requests[client_ip]
            self._prune(bucket, cutoff)
            if len(bucket) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0

    def is_login_blocked(
        self, client_ip: str, email: str, max_failures: int, window_seconds: int
    ) -> Tuple[bool, int]:
        """Return (blocked, retry_after_seconds) if failed logins reached threshold."""
        key = (client_ip, email.strip().lower())
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._failed_logins[key]
            self._prune(bucket, cutoff)
            if len(bucket) >= max_failures:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return True, retry_after
            return False, 0

    def record_login_failure(self, client_ip: str, email: str, window_seconds: int) -> None:
        """Record a failed authentication attempt for throttling."""
        key = (client_ip, email.strip().lower())
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._failed_logins[key]
            self._prune(bucket, cutoff)
            bucket.append(now)

    def clear_login_failures(self, client_ip: str, email: str) -> None:
        """Clear failed login counter after successful authentication."""
        key = (client_ip, email.strip().lower())
        with self._lock:
            self._failed_logins.pop(key, None)

    def reset(self) -> None:
        """Clear all counters (intended for isolated test cleanup)."""
        with self._lock:
            self._ip_requests.clear()
            self._failed_logins.clear()


class HybridRedisAuthRateLimiter:
    """
    Production-ready distributed auth limiter using Redis when reachable, backed by
    InMemoryAuthRateLimiter so unit tests and local dev work seamlessly without Redis.
    """

    def __init__(self) -> None:
        self._memory = InMemoryAuthRateLimiter()
        self._redis_client: Optional[Any] = None
        self._redis_checked = False

    def _get_redis(self) -> Optional[Any]:
        if settings.ENVIRONMENT.strip().lower() != "production" and not settings.REQUIRE_REDIS_READINESS:
            return None
        if self._redis_checked:
            return self._redis_client
        self._redis_checked = True
        try:
            import redis

            client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                password=settings.REDIS_PASSWORD,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
                decode_responses=True,
            )
            client.ping()
            self._redis_client = client
        except Exception:
            self._redis_client = None
        return self._redis_client

    def check_ip_burst(self, client_ip: str, max_requests: int, window_seconds: int) -> Tuple[bool, int]:
        client = self._get_redis()
        if client is not None:
            try:
                rkey = f"medivora:rl:ip:{client_ip}"
                count = int(client.incr(rkey))
                if count == 1:
                    client.expire(rkey, window_seconds)
                if count > max_requests:
                    ttl = max(1, int(client.ttl(rkey) or window_seconds))
                    return False, ttl
                return True, 0
            except Exception as exc:
                logger.warning("Redis check_ip_burst fallback to in-memory limiter: %s", exc)
        return self._memory.check_ip_burst(client_ip, max_requests, window_seconds)

    def is_login_blocked(
        self, client_ip: str, email: str, max_failures: int, window_seconds: int
    ) -> Tuple[bool, int]:
        client = self._get_redis()
        if client is not None:
            try:
                rkey = f"medivora:rl:fail:{client_ip}:{email.strip().lower()}"
                raw = client.get(rkey)
                if raw is not None and int(raw) >= max_failures:
                    ttl = max(1, int(client.ttl(rkey) or window_seconds))
                    return True, ttl
                return False, 0
            except Exception as exc:
                logger.warning("Redis is_login_blocked fallback to in-memory limiter: %s", exc)
        return self._memory.is_login_blocked(client_ip, email, max_failures, window_seconds)

    def record_login_failure(self, client_ip: str, email: str, window_seconds: int) -> None:
        client = self._get_redis()
        if client is not None:
            try:
                rkey = f"medivora:rl:fail:{client_ip}:{email.strip().lower()}"
                count = int(client.incr(rkey))
                if count == 1:
                    client.expire(rkey, window_seconds)
                return
            except Exception as exc:
                logger.warning("Redis record_login_failure fallback to in-memory limiter: %s", exc)
        self._memory.record_login_failure(client_ip, email, window_seconds)

    def clear_login_failures(self, client_ip: str, email: str) -> None:
        client = self._get_redis()
        if client is not None:
            try:
                rkey = f"medivora:rl:fail:{client_ip}:{email.strip().lower()}"
                client.delete(rkey)
                return
            except Exception as exc:
                logger.warning("Redis clear_login_failures fallback to in-memory limiter: %s", exc)
        self._memory.clear_login_failures(client_ip, email)

    def reset(self) -> None:
        self._memory.reset()
        self._redis_checked = False
        self._redis_client = None


auth_rate_limiter = HybridRedisAuthRateLimiter()
