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


def test_worker_indexes_sources_and_runs_similarity(world, make_client, celery_worker, tmp_path):
    """Source upload -> processing job -> indexing follow-up -> similarity job, all via Redis/Celery."""
    from tests.fixtures import similarity_corpus as C

    admin = make_client("admin.a@example.test")
    repo = admin.post("/api/v1/repositories", json={"name": "Refs", "repository_type": "institution_owned",
                                                    "scope": "institution"}).json()
    p = tmp_path / "src.txt"
    p.write_text(C.EN["rivers"], encoding="utf-8")
    with open(p, "rb") as fh:
        src = admin.post(f"/api/v1/repositories/{repo['id']}/sources",
                         files={"file": ("src.txt", fh, "text/plain")}).json()
    job, _ = _wait(admin, src["processing_job_id"])
    assert job["status"] == "COMPLETED"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        s = admin.get(f"/api/v1/sources/{src['id']}").json()
        if s["latest_version"]["indexing_status"] not in ("pending", "indexing"):
            break
        time.sleep(0.3)
    assert s["latest_version"]["indexing_status"] == "indexed"

    t = make_client("teacher.a@example.test")
    text, span, n = C.insert_passage(C.FILLER_EN, C.EN["rivers"], 0, 30, 10)
    q = tmp_path / "sub.txt"
    q.write_text(text, encoding="utf-8")
    doc = t.upload(q, mime="text/plain").json()
    _wait(t, doc["job"]["id"])
    run = t.post(f"/api/v1/documents/{doc['id']}/similarity", json={}).json()
    assert run["status"] == "QUEUED"  # returned before matching: nothing is pretended
    job, _ = _wait(t, run["job_id"])
    assert job["status"] == "COMPLETED" and job["progress"]["stages_completed"] == 16
    done = t.get(f"/api/v1/similarity/runs/{run['id']}").json()
    assert done["status"] == "COMPLETED"
    assert done["report"]["union_matched_word_count"] == n


@pytest.fixture
def database_broker_worker(migrated_db, monkeypatch, tmp_path):
    """A real worker whose job queue is the PostgreSQL database (AG_BROKER_URL=sqla+postgresql…), as in the
    Windows app's one-PC mode, where there is no Redis."""
    from ag_core.config import get_settings
    from ag_core.queue import celery_app

    broker = "sqla+" + migrated_db
    monkeypatch.setattr(get_settings(), "job_dispatch", "celery")
    monkeypatch.setattr(get_settings(), "broker_url", broker)
    # the producer in this process: point the existing Celery app at the database queue
    monkeypatch.setitem(celery_app.conf, "broker_url", broker)
    monkeypatch.setitem(celery_app.conf, "broker_transport_options", {"pool_pre_ping": True})
    celery_app.pool.force_close_all()
    celery_app._pool = None
    celery_app.amqp._producer_pool = None
    env = dict(os.environ, AG_JOB_DISPATCH="celery", AG_BROKER_URL=broker, AG_REDIS_URL="redis://127.0.0.1:1/0")
    log = open(tmp_path / "worker.log", "wb")  # noqa: SIM115
    proc = subprocess.Popen(
        [sys.executable, "-m", "celery", "-A", "ag_worker.main", "worker", "--pool", "solo", "--concurrency", "1",
         "--queues", "academicguard", "--hostname", "pytest-db@%h", "--without-gossip", "--without-mingle",
         "--without-heartbeat", "--loglevel", "INFO"],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    yield proc
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
    log.close()
    celery_app.pool.force_close_all()
    celery_app._pool = None
    celery_app.amqp._producer_pool = None


def test_worker_with_the_database_as_job_queue(world, make_client, fx, database_broker_worker, tmp_path):
    from ag_core.services import operations

    assert operations.broker_ok()
    api = make_client("teacher.a@example.test")
    r = api.upload(fx("greek_english.pdf"), mime="application/pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["job"]["status"] == "QUEUED"
    job, _ = _wait(api, doc["job"]["id"])
    assert job["status"] == "COMPLETED", (job, (tmp_path / "worker.log").read_text(errors="replace")[-3000:])
    assert "τεχνητή νοημοσύνη" in api.get(f"/api/v1/documents/{doc['id']}/text").json()["text"]
    assert operations.queue_depth() == 0
    assert database_broker_worker.poll() is None
