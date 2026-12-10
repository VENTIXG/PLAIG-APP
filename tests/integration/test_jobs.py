"""Job lifecycle: queueing, cancellation, retry, idempotency, worker recovery, engine contracts."""

import uuid
from datetime import timedelta

import pytest
from ag_core.models import AnalysisJob, AnalysisRun, DocumentBlock, DocumentSentence, JobStatus
from sqlalchemy import func, select, update

pytestmark = pytest.mark.integration


@pytest.fixture
def no_dispatch(monkeypatch):
    from ag_core.config import get_settings

    monkeypatch.setattr(get_settings(), "job_dispatch", "none")


def _queued_doc(api, fx, name="english.txt", mime="text/plain"):
    r = api.upload(fx(name), mime=mime)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["job"]["status"] == "QUEUED"
    assert doc["job"]["progress"]["stages_completed"] == 0  # no invented progress
    return doc


def test_queued_job_reports_real_state(world, make_client, fx, no_dispatch):
    api = make_client("teacher.a@example.test")
    doc = _queued_doc(api, fx)
    assert doc["version"]["processing_status"] == "pending"
    st = api.get(f"/api/v1/documents/{doc['id']}/status").json()
    assert st["status"] == "QUEUED" and st["progress"]["fraction"] == 0.0 and st["stages"] == []
    assert api.get(f"/api/v1/documents/{doc['id']}/text").status_code == 404


def test_cancel_queued_job_and_runner_respects_it(world, make_client, fx, no_dispatch):
    from ag_core.services.jobs import run_processing_job

    api = make_client("teacher.a@example.test")
    doc = _queued_doc(api, fx)
    job_id = doc["job"]["id"]
    r = api.post(f"/api/v1/jobs/{job_id}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    assert run_processing_job(uuid.UUID(job_id)).status == "CANCELLED"  # a late worker does nothing
    assert api.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 409


def test_cancel_running_job_is_cooperative(world, make_client, fx, no_dispatch, db):
    from ag_core.services.jobs import run_processing_job

    api = make_client("teacher.a@example.test")
    doc = _queued_doc(api, fx)
    job_id = uuid.UUID(doc["job"]["id"])
    db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(
        status=JobStatus.RUNNING, lease_owner="other-worker", heartbeat_at=func.now()))
    db.commit()
    r = api.post(f"/api/v1/jobs/{job_id}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "RUNNING" and r.json()["cancel_requested"] is True
    # the next stage boundary observes the flag
    assert run_processing_job(job_id, worker_id="other-worker").status == "CANCELLED"
    assert api.get(f"/api/v1/jobs/{job_id}").json()["status"] == "CANCELLED"


def test_retry_after_cancel_then_process(world, make_client, fx, no_dispatch, monkeypatch):
    from ag_core.config import get_settings

    api = make_client("teacher.a@example.test")
    doc = _queued_doc(api, fx)
    job_id = doc["job"]["id"]
    api.post(f"/api/v1/jobs/{job_id}/cancel")
    monkeypatch.setattr(get_settings(), "job_dispatch", "inline")
    r = api.post(f"/api/v1/jobs/{job_id}/retry")
    assert r.status_code == 200, r.text
    j = api.get(f"/api/v1/jobs/{job_id}").json()
    assert j["status"] == "COMPLETED" and j["manual_retries"] == 1
    assert api.post(f"/api/v1/jobs/{job_id}/retry").status_code == 409  # completed jobs are not retryable


def test_retry_limit(world, make_client, fx, monkeypatch):
    from ag_core.config import get_settings

    monkeypatch.setattr(get_settings(), "job_max_manual_retries", 2)
    api = make_client("teacher.a@example.test")
    doc = api.upload(fx("truncated.pdf"), mime="application/pdf").json()
    job_id = doc["job"]["id"]
    assert doc["job"]["status"] == "FAILED"
    for _ in range(2):
        assert api.post(f"/api/v1/jobs/{job_id}/retry").status_code == 200
        assert api.get(f"/api/v1/jobs/{job_id}").json()["status"] == "FAILED"  # deterministic failure
    r = api.post(f"/api/v1/jobs/{job_id}/retry")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RETRY_LIMIT_REACHED"


def test_reprocessing_is_idempotent(world, make_client, fx, db):
    """Running the pipeline again for the same version replaces derived rows instead of duplicating."""
    from ag_core.services.jobs import run_processing_job

    api = make_client("teacher.a@example.test")
    doc = api.upload(fx("greek.rtf"), mime="application/rtf").json()
    job_id = uuid.UUID(doc["job"]["id"])
    n_blocks = db.scalar(select(func.count()).select_from(DocumentBlock))
    n_sents = db.scalar(select(func.count()).select_from(DocumentSentence))
    assert n_blocks > 0 and n_sents > 0
    assert run_processing_job(job_id).status == "COMPLETED"  # terminal: no-op
    db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(status=JobStatus.QUEUED))
    db.commit()
    assert run_processing_job(job_id).status == "COMPLETED"
    assert db.scalar(select(func.count()).select_from(DocumentBlock)) == n_blocks
    assert db.scalar(select(func.count()).select_from(DocumentSentence)) == n_sents
    assert db.scalar(select(func.count()).select_from(AnalysisJob)) == 1


def test_duplicate_job_creation_rejected_by_idempotency_key(world, make_client, fx, db):
    from ag_core.models import DocumentVersion
    from ag_core.services.jobs import create_processing_job
    from sqlalchemy.exc import IntegrityError

    api = make_client("teacher.a@example.test")
    doc = api.upload(fx("english.txt"), mime="text/plain").json()
    v = db.execute(select(DocumentVersion).where(DocumentVersion.document_id == doc["id"])).scalar_one()
    with pytest.raises(IntegrityError):
        create_processing_job(db, v, world.inst_a.id, world.teacher_a.id)
        db.commit()
    db.rollback()


def test_concurrent_worker_is_rejected_while_lease_is_live(world, make_client, fx, no_dispatch, db):
    from ag_core.services.jobs import run_processing_job

    api = make_client("teacher.a@example.test")
    doc = _queued_doc(api, fx)
    job_id = uuid.UUID(doc["job"]["id"])
    db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(
        status=JobStatus.RUNNING, lease_owner="worker-1", heartbeat_at=func.now(), attempts=1))
    db.commit()
    assert run_processing_job(job_id, worker_id="worker-2").status == "BUSY"


def test_stale_running_job_is_recovered(world, make_client, fx, no_dispatch, db):
    from ag_core.services.jobs import recover_stale_jobs, run_processing_job

    api = make_client("teacher.a@example.test")
    doc = _queued_doc(api, fx)
    job_id = uuid.UUID(doc["job"]["id"])
    db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(
        status=JobStatus.RUNNING, lease_owner="dead-worker", attempts=1,
        heartbeat_at=func.now() - timedelta(hours=2)))
    db.commit()
    out = recover_stale_jobs(db)
    db.commit()
    assert out["requeued"] == [job_id]  # the worker's recovery task dispatches requeued jobs
    j = api.get(f"/api/v1/jobs/{job_id}").json()
    assert j["status"] == "QUEUED" and j["error"]["code"] == "WORKER_LOST"
    assert run_processing_job(job_id, worker_id="new-worker").status == "COMPLETED"


def test_stale_job_fails_when_attempts_exhausted(world, make_client, fx, no_dispatch, db):
    from ag_core.services.jobs import recover_stale_jobs

    api = make_client("teacher.a@example.test")
    doc = _queued_doc(api, fx)
    job_id = uuid.UUID(doc["job"]["id"])
    db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(
        status=JobStatus.RUNNING, lease_owner="dead", attempts=3, max_attempts=3,
        heartbeat_at=func.now() - timedelta(hours=2)))
    db.commit()
    out = recover_stale_jobs(db)
    db.commit()
    assert out["failed"] == [job_id]
    j = api.get(f"/api/v1/jobs/{job_id}").json()
    assert j["status"] == "FAILED" and j["error"]["code"] == "WORKER_LOST"


def test_missing_original_fails_validation(world, make_client, fx, no_dispatch):
    from ag_core.services.jobs import run_processing_job
    from ag_core.storage import get_storage

    api = make_client("teacher.a@example.test")
    doc = _queued_doc(api, fx)
    from ag_core.db import session_scope
    from ag_core.models import DocumentVersion

    with session_scope() as s:
        key = s.execute(select(DocumentVersion.storage_key).where(
            DocumentVersion.document_id == uuid.UUID(doc["id"]))).scalar_one()
    get_storage().delete(key)
    out = run_processing_job(uuid.UUID(doc["job"]["id"]))
    assert out.status == "FAILED"
    j = api.get(f"/api/v1/jobs/{doc['job']['id']}").json()
    assert j["error"]["code"] == "MALFORMED_DOCUMENT" or j["error"]["code"].startswith("DOCUMENT")


def test_broker_outage_leaves_job_queued(world, make_client, fx, monkeypatch):
    from ag_core.config import get_settings

    monkeypatch.setattr(get_settings(), "job_dispatch", "celery")
    from ag_core.queue import celery_app

    def boom(*a, **k):
        raise ConnectionError("broker down")

    monkeypatch.setattr(celery_app, "send_task", boom)
    api = make_client("teacher.a@example.test")
    r = api.upload(fx("english.txt"), mime="text/plain")
    assert r.status_code == 201
    assert r.json()["job"]["status"] == "QUEUED"
    from ag_core.db import session_scope

    with session_scope() as s:
        job = s.get(AnalysisJob, uuid.UUID(r.json()["job"]["id"]))
        assert job.dispatched_at is None  # recovery sweep will publish it once the broker is back


# --------------------------------------------------------------------- engine contracts


def test_analyses_report_unavailable_engines_without_scores(world, make_client, fx, db):
    """Phase 2 update: similarity and integrity are now available engines. Unavailable engines
    (AI writing, translated matching) still produce runs with a status and no result; similarity
    with nothing to compare against is NOT_ELIGIBLE with a reason code, never 0%."""
    api = make_client("teacher.a@example.test")
    doc = api.upload(fx("prose_300.txt"), mime="text/plain").json()
    g = api.get(f"/api/v1/documents/{doc['id']}/analyses").json()
    codes = {e["engine"]: e["code"] for e in g["engines"]}
    assert codes == {"ai_writing": "AI_MODEL_UNAVAILABLE", "similarity": "SIMILARITY_ENGINE_AVAILABLE",
                     "translated_similarity": "TRANSLATED_MATCHING_UNAVAILABLE",
                     "integrity": "INTEGRITY_INSPECTION_AVAILABLE"}
    avail = {e["engine"]: e["available"] for e in g["engines"]}
    assert avail == {"ai_writing": False, "similarity": True, "translated_similarity": False, "integrity": True}
    r = api.post(f"/api/v1/documents/{doc['id']}/analyses",
                 json={"engines": ["ai_writing", "similarity", "translated_similarity"]})
    assert r.status_code == 200
    runs = {x["engine"]: x for x in r.json()["runs"]}
    assert runs["ai_writing"]["status"] == "MODEL_UNAVAILABLE"
    assert runs["translated_similarity"]["status"] == "MODEL_UNAVAILABLE"
    # teacher A has no repositories and selected no documents: nothing to compare against
    assert runs["similarity"]["status"] == "NOT_ELIGIBLE"
    assert runs["similarity"]["status_reason"] == "NO_COMPARISON_TARGETS"
    assert all(x["result_summary"] is None for x in runs.values())
    for x in runs.values():
        assert set(x) == {"id", "engine", "status", "status_reason", "engine_version", "result_summary",
                          "created_at"}
    assert "%" not in r.text
    assert db.scalar(select(func.count()).select_from(AnalysisRun)) == 3


def test_capabilities_are_truthful(world, make_client, monkeypatch):
    from ag_core.config import get_settings

    monkeypatch.setattr(get_settings(), "ocr_command", "/nonexistent/tesseract")
    caps = {c["code"]: c for c in make_client("teacher.a@example.test").get("/api/v1/system/capabilities").json()}
    for code in ("PDF_SUPPORTED", "DOCX_SUPPORTED", "TXT_SUPPORTED", "RTF_SUPPORTED",
                 "GREEK_TOKENIZATION_AVAILABLE", "ENGLISH_TOKENIZATION_AVAILABLE"):
        assert caps[code]["available"] is True
    assert caps["OCR_UNAVAILABLE"]["available"] is False
    assert caps["AI_MODEL_UNAVAILABLE"]["available"] is False
    assert caps["SIMILARITY_ENGINE_AVAILABLE"]["available"] is True
    assert caps["SEMANTIC_MODEL_UNAVAILABLE"]["available"] is False
    assert caps["TRANSLATED_MATCHING_UNAVAILABLE"]["available"] is False
    assert caps["INTERNET_SEARCH_NOT_CONFIGURED"]["available"] is False
    assert caps["URL_INGESTION_DISABLED"]["available"] is False
    assert "EXTERNAL_TRANSMISSION_ENABLED" not in caps  # the privacy safeguard is in effect


def test_health_endpoint(make_client, db_clean, monkeypatch):
    api = make_client()
    r = api.get("/api/v1/system/health")
    assert r.status_code in (200, 503)
    body = r.json()
    assert body["components"]["database"] == "ok" and body["components"]["storage"] == "ok"
    from ag_core.config import get_settings

    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    r = api.get("/api/v1/system/health")
    assert r.status_code == 503 and r.json()["components"]["broker"] == "unavailable"
    assert api.get("/health").status_code == 200


def test_error_responses_are_structured_without_internals(world, make_client):
    api = make_client("teacher.a@example.test")
    r = api.post("/api/v1/classrooms", json={"name": ""})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "Traceback" not in r.text
    r = api.get("/api/v1/nope")
    assert r.status_code == 404 and "error" in r.json()
