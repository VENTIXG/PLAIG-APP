"""End-to-end background processing through Redis and a real Celery worker process."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.celery]

ROOT = Path(__file__).resolve().parents[2]


def _redis_ok() -> bool:
    try:
        import redis
        from ag_core.config import get_settings

        redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=2).ping()
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture
def celery_worker(migrated_db, monkeypatch, tmp_path):
    if not _redis_ok():
        pytest.skip("Redis is not reachable")
    import redis
    from ag_core.config import get_settings

    redis.Redis.from_url(get_settings().redis_url).flushdb()  # isolated test database only
    monkeypatch.setattr(get_settings(), "job_dispatch", "celery")
    env = dict(os.environ, AG_JOB_DISPATCH="celery")
    log = open(tmp_path / "worker.log", "wb")  # noqa: SIM115
    proc = subprocess.Popen(
        [sys.executable, "-m", "celery", "-A", "ag_worker.main", "worker", "--pool", "solo", "--concurrency", "1",
         "--queues", "academicguard", "--hostname", "pytest@%h", "--without-gossip", "--without-mingle",
         "--loglevel", "INFO"],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    yield proc
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
    log.close()


def _wait(api, job_id, timeout=90):
    deadline = time.monotonic() + timeout
    seen = []
    while time.monotonic() < deadline:
        j = api.get(f"/api/v1/jobs/{job_id}").json()
        seen.append(j["status"])
        if j["status"] in ("COMPLETED", "PARTIAL", "FAILED", "CANCELLED"):
            return j, seen
        time.sleep(0.3)
    raise AssertionError(f"job {job_id} did not finish; statuses seen: {sorted(set(seen))}")


def test_worker_processes_uploaded_documents(world, make_client, fx, celery_worker, tmp_path):
    api = make_client("teacher.a@example.test")
    r = api.upload(fx("greek_english.pdf"), mime="application/pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["job"]["status"] == "QUEUED"  # returned before processing: nothing is pretended
    job, _ = _wait(api, doc["job"]["id"])
    assert job["status"] == "COMPLETED", job
    assert job["progress"]["stages_completed"] == 5
    text = api.get(f"/api/v1/documents/{doc['id']}/text").json()["text"]
    assert "τεχνητή νοημοσύνη" in text

    r2 = api.upload(fx("truncated.pdf"), mime="application/pdf")
    job2, _ = _wait(api, r2.json()["job"]["id"])
    assert job2["status"] == "FAILED" and job2["error"]["code"] == "MALFORMED_DOCUMENT"
    assert celery_worker.poll() is None  # a malformed document does not crash the worker
