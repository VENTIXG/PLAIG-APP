"""Per-user API rate limits (Phase 5): fixed one-minute windows counted in Redis.

Applied to authenticated requests in ``ag_api.deps.current_principal``. Buckets:

* ``write``  — every state-changing request (POST/PUT/PATCH/DELETE), including uploads and analysis runs;
* ``search`` — full-text source search;
* ``export`` — report exports (PDF/CSV/JSON, bulk).

A limit of 0 disables a bucket. If Redis is unreachable the request is allowed and a warning is logged
(availability is preferred over blocking teachers; login throttling is separate and stored in PostgreSQL).
Counters hold only the user id and a window number — no request content."""

from __future__ import annotations

import logging
import threading
import time

import redis

from .config import get_settings
from .errors import RateLimited

log = logging.getLogger("academicguard.ratelimit")
_lock = threading.Lock()
_client: redis.Redis | None = None


def _redis() -> redis.Redis:
    global _client
    with _lock:
        if _client is None:
            _client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
        return _client


def limits() -> dict[str, int]:
    s = get_settings()
    return {"write": s.api_rate_limit_write_per_minute, "search": s.api_rate_limit_search_per_minute,
            "export": s.api_rate_limit_export_per_minute}


def bucket_for(method: str, path: str) -> list[str]:
    buckets = []
    if method not in ("GET", "HEAD", "OPTIONS"):
        buckets.append("write")
    if path.endswith("/search/sources"):
        buckets.append("search")
    if path.endswith("/export") or path.endswith("/exports/documents"):
        buckets.append("export")
    return buckets


def hit(user_id: str, method: str, path: str) -> None:
    configured = limits()
    now = time.time()
    window = int(now // 60)
    for bucket in bucket_for(method, path):
        limit = configured.get(bucket, 0)
        if limit <= 0:
            continue
        key = f"ag:rl:{bucket}:{user_id}:{window}"
        try:
            pipe = _redis().pipeline()
            pipe.incr(key)
            pipe.expire(key, 120)
            count, _ = pipe.execute()
        except redis.RedisError:
            log.warning("rate limiter unavailable; request allowed", extra={"bucket": bucket})
            return
        if int(count) > limit:
            raise RateLimited("Too many requests. Please wait a minute and try again.",
                              details={"bucket": bucket, "limit_per_minute": limit,
                                       "retry_after_seconds": 60 - int(now) % 60})
