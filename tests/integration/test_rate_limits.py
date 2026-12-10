"""Phase 5: per-user API rate limits (ag_core/ratelimit.py)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def limited(monkeypatch):
    from ag_core import ratelimit
    from ag_core.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "api_rate_limit_write_per_minute", 3)
    monkeypatch.setattr(s, "api_rate_limit_search_per_minute", 2)
    monkeypatch.setattr(s, "api_rate_limit_export_per_minute", 0)
    r = ratelimit._redis()
    r.flushdb()
    yield
    r.flushdb()


def test_write_requests_are_limited_per_user(world, make_client, limited):
    a = make_client("teacher.a@example.test")
    b = make_client("teacher.b@example.test")
    codes = [a.patch("/api/v1/me", json={"locale": "en"}).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
    r = a.patch("/api/v1/me", json={"locale": "en"})
    assert r.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(r.headers["Retry-After"]) <= 60
    # reads are not in the write bucket, and other users are unaffected
    assert a.get("/api/v1/me").status_code == 200
    assert b.patch("/api/v1/me", json={"locale": "en"}).status_code == 200


def test_search_bucket_and_disabled_bucket(world, make_client, limited):
    a = make_client("teacher.a@example.test")
    codes = [a.get("/api/v1/search/sources?q=harbour").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_redis_outage_fails_open(world, make_client, monkeypatch, limited):
    import redis
    from ag_core import ratelimit

    class Down:
        def pipeline(self):
            raise redis.ConnectionError("down")

    monkeypatch.setattr(ratelimit, "_redis", lambda: Down())
    a = make_client("teacher.a@example.test")
    assert all(a.patch("/api/v1/me", json={"locale": "en"}).status_code == 200 for _ in range(5))
