"""Phase 5: reliability and failure recovery (complements tests/integration/test_jobs.py, which covers
worker loss, stale leases, retries, cancellation, broker outage and idempotency).

Checked here: concurrent report exclusions, storage failure during upload, a similarity stage crashing,
interrupted source indexing, and that no failed operation produces a report with a number."""

from __future__ import annotations

import threading
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from tests.fixtures import independent_corpus as C
from tests.integration.test_similarity import add_src, mk_repo, run, submit

pytestmark = pytest.mark.integration


@pytest.fixture
def analysed(world, make_client, tmp_path):
    adm = make_client("admin.a@example.test")
    t = make_client("teacher.a@example.test")
    repo = mk_repo(adm)
    a = add_src(adm, repo["id"], tmp_path, "A", C.PAD_A + C.P["lighthouse"] + " " + C.P["bees"])
    b = add_src(adm, repo["id"], tmp_path, "B", C.PAD_B + C.P["glacier"])
    text = " ".join([C.FILLER[0], C.P["lighthouse"], C.P["bees"], C.P["glacier"], C.FILLER[1]])
    d = submit(t, tmp_path, text)
    r = run(t, d["id"])
    return {"t": t, "make": make_client, "run": r["id"], "doc": d["id"], "a": a["id"], "b": b["id"],
            "total": C.words(text), "tmp": tmp_path, "repo": repo["id"], "adm": adm}


def test_concurrent_exclusions_get_distinct_revisions_and_correct_results(analysed):
    """Six teachers' sessions change filters at the same moment: every request succeeds, revision
    numbers are unique and consecutive, and each revision's figure matches its own filters."""
    clients = [analysed["make"]("teacher.a@example.test") for _ in range(6)]
    variants = [[analysed["a"]], [analysed["b"]], [], [analysed["a"], analysed["b"]], [analysed["a"]], []]
    expected = {(analysed["a"],): 22, (analysed["b"],): 26 + 21, (): 69, (analysed["a"], analysed["b"]): 0}
    out: list = [None] * 6
    barrier = threading.Barrier(6)

    def go(i):
        barrier.wait()
        out[i] = clients[i].post(f"/api/v1/similarity/runs/{analysed['run']}/revisions",
                                 json={"filters": {"excluded_source_ids": variants[i]}})

    ths = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    assert [r.status_code for r in out] == [201] * 6, [r.text[:200] for r in out]
    revs = sorted(r.json()["revision"] for r in out)
    assert revs == list(range(2, 8))
    for i, r in enumerate(out):
        key = tuple(sorted(variants[i]))
        key = key if key in expected else tuple(variants[i])
        assert r.json()["result"]["union_matched_word_count"] == expected[key]


def test_storage_failure_during_upload_leaves_no_record(world, make_client, tmp_path, db, monkeypatch):
    from ag_api.main import create_app
    from ag_core.models import Document
    from ag_core.storage import LocalFileStorage
    from fastapi.testclient import TestClient

    from tests.conftest import ApiClient

    t = ApiClient(TestClient(create_app(), raise_server_exceptions=False))  # see the real 500 response
    assert t.login("teacher.a@example.test").status_code == 200
    before = db.scalar(select(func.count()).select_from(Document))

    def broken(self, staged, *, prefix="originals"):
        raise OSError("disk full (simulated)")

    monkeypatch.setattr(LocalFileStorage, "put_file", broken)
    p = tmp_path / "x.txt"
    p.write_text(C.FILLER[0] * 5, encoding="utf-8")
    r = t.upload(p, mime="text/plain")
    assert r.status_code == 500 and r.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "disk full" not in r.text  # no internals in the response
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Document)) == before


def test_crashing_similarity_stage_fails_the_run_without_a_figure_and_can_be_retried(analysed, monkeypatch):
    from ag_core.services import similarity_pipeline as pl

    t = analysed["t"]
    real = pl.verify_exact

    def boom(*a, **k):
        raise RuntimeError("simulated crash")

    monkeypatch.setattr(pl, "verify_exact", boom)
    r = t.post(f"/api/v1/documents/{analysed['doc']}/similarity", json={})
    assert r.status_code == 202
    run_ = t.get(f"/api/v1/similarity/runs/{r.json()['id']}").json()
    job = t.get(f"/api/v1/jobs/{run_['job_id']}").json()
    assert run_["status"] in ("FAILED", "QUEUED") and run_["report"] is None
    assert job["status"] in ("FAILED", "QUEUED") and job["error"] is not None
    analyses = t.get(f"/api/v1/documents/{analysed['doc']}/analyses").json()
    for x in analyses["runs"]:
        if x.get("engine") == "similarity" and x.get("status") != "COMPLETED":
            assert x.get("result_summary") is None
    monkeypatch.setattr(pl, "verify_exact", real)
    if job["status"] == "FAILED":
        assert t.post(f"/api/v1/jobs/{job['id']}/retry").status_code in (200, 202)
    else:
        from ag_core.services.similarity import run_similarity_job
        run_similarity_job(uuid.UUID(job["id"]), worker_id="w2")
    done = t.get(f"/api/v1/similarity/runs/{r.json()['id']}").json()
    assert done["status"] == "COMPLETED" and done["report"]["union_matched_word_count"] == 69


def test_interrupted_source_indexing_is_recovered(analysed, db, monkeypatch):
    from ag_core.models import AnalysisJob, JobStatus, JobType
    from ag_core.services import indexing
    from ag_core.services.jobs import recover_stale_jobs

    adm = analysed["adm"]
    monkeypatch.setattr("ag_core.dispatch.dispatch_job", lambda *a, **k: None, raising=False)
    s = add_src(adm, analysed["repo"], analysed["tmp"], "late", C.PAD_C + C.P["bridge"] + " " + C.P["market"])
    job = db.execute(select(AnalysisJob).where(AnalysisJob.job_type == JobType.SOURCE_INDEXING)
                     .order_by(AnalysisJob.queued_at.desc()).limit(1)).scalar_one()
    # simulate a worker that died while indexing: RUNNING with an expired heartbeat
    db.execute(update(AnalysisJob).where(AnalysisJob.id == job.id).values(
        status=JobStatus.RUNNING, lease_owner="dead-worker", attempts=1, heartbeat_at=func.now() - timedelta(hours=2)))
    db.commit()
    out = recover_stale_jobs(db)
    db.commit()
    assert job.id in out["requeued"]
    assert indexing.run_indexing_job(job.id, worker_id="new-worker").status == "COMPLETED"
    src = adm.get(f"/api/v1/sources/{s['id']}").json()
    assert src["latest_version"]["indexing_status"] == "indexed" and src["latest_version"]["fingerprint_count"] > 0
