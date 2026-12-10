"""Phase 3 integration tests: AI-writing API, job, registry gate, authorization (IDOR), deletion
cascade and failure handling.

Models here are TEST FIXTURES (tests/fixtures/ai_models.py) that react only to an artificial
marker token; registry reports are TEST FIXTURE reports. Nothing here measures detection quality
(that is ml/pipeline/evaluate.py on held-out data)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from tests.fixtures.ai_models import build_fixture_artifact, fixture_report, marker_paragraph
from tests.fixtures.builders import prose_words

pytestmark = pytest.mark.integration

GREEK = ("Η τεχνητή νοημοσύνη αλλάζει τον τρόπο με τον οποίο γράφουμε κείμενα στο πανεπιστήμιο. Οι φοιτητές "
         "χρησιμοποιούν νέα εργαλεία, ενώ οι διδάσκοντες αναζητούν δίκαιους τρόπους αξιολόγησης της εργασίας τους.\n\n")


def submit(api, tmp_path, text):
    p = tmp_path / f"sub-{uuid.uuid4().hex[:8]}.txt"
    p.write_text(text, encoding="utf-8")
    r = api.upload(p, mime="text/plain")
    assert r.status_code == 201, r.text
    return r.json()


def request(api, doc_id, expect=202):
    r = api.post(f"/api/v1/documents/{doc_id}/ai-writing")
    assert r.status_code == expect, r.text
    return r.json()


def detail(api, result_id, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    r = api.get(f"/api/v1/ai-writing/results/{result_id}?{q}")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def model_dir(tmp_path, monkeypatch):
    from ag_ai_detection.model import clear_cache
    from ag_core.config import get_settings

    d = tmp_path / "models"
    d.mkdir()
    monkeypatch.setattr(get_settings(), "ai_model_dir", str(d))
    clear_cache()
    yield d
    clear_cache()


@pytest.fixture
def fixture_model(model_dir, db):
    """Register a TEST FIXTURE model as validated for English through the real registry gate."""
    from ag_core.services.ai_writing import register_model

    path = model_dir / "fixture-en.json.gz"
    build_fixture_artifact(path)
    entry = register_model(db, path.name, fixture_report(path))
    db.commit()
    assert entry.status == "validated" and entry.languages == ["en"]
    return entry


# ----------------------------------------------------------------------------- unavailable


def test_without_validated_model_result_is_model_unavailable(world, make_client, tmp_path, db):
    from ag_core.models import AiWindowPrediction

    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(500))
    r = request(t, doc["id"])
    assert r["status"] == "model_unavailable" and r["reason_code"] == "NO_VALIDATED_MODEL"
    assert r["summary"] is None and r["job_id"] is None and r["qualifying_words"] is None
    assert r["limitations"]
    assert db.execute(select(func.count()).select_from(AiWindowPrediction)).scalar() == 0
    a = t.get(f"/api/v1/documents/{doc['id']}/analyses").json()
    assert {e["engine"]: e["code"] for e in a["engines"]}["ai_writing"] == "AI_MODEL_UNAVAILABLE"
    runs = [x for x in a["runs"] if x["engine"] == "ai_writing"]
    assert runs and runs[0]["status"] == "MODEL_UNAVAILABLE" and runs[0]["result_summary"] is None


def test_registered_but_not_validated_model_never_runs(world, make_client, tmp_path, db, model_dir):
    from ag_core.services.ai_writing import register_model

    path = model_dir / "fail.json.gz"
    build_fixture_artifact(path)
    entry = register_model(db, path.name, fixture_report(path, passed=False))
    db.commit()
    assert entry.status == "registered"
    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(500))
    assert request(t, doc["id"])["status"] == "model_unavailable"


def test_registry_rejects_report_for_another_artifact(world, db, model_dir):
    from ag_core.errors import ValidationFailed
    from ag_core.services.ai_writing import register_model

    a, b = model_dir / "a.json.gz", model_dir / "b.json.gz"
    build_fixture_artifact(a)
    build_fixture_artifact(b, bias=-3.0)
    with pytest.raises(ValidationFailed) as e:
        register_model(db, a.name, fixture_report(b))
    assert e.value.code == "EVALUATION_ARTIFACT_MISMATCH"
    rep = fixture_report(a)
    rep["criteria"] = "something-else"
    with pytest.raises(ValidationFailed) as e:
        register_model(db, a.name, rep)
    assert e.value.code == "EVALUATION_CRITERIA_MISMATCH"
    with pytest.raises(Exception):  # noqa: B017 - path traversal refused before any file access
        register_model(db, "../a.json.gz", fixture_report(a))


# ----------------------------------------------------------------------------- analysis


def test_english_document_is_analysed_with_layer_b_offsets(world, make_client, tmp_path, db, fixture_model):
    from ag_core.models import AnalysisRun

    t = make_client("teacher.a@example.test")
    text = prose_words(400) + "\n\n" + marker_paragraph(200) + "\n\n" + prose_words(200)
    doc = submit(t, tmp_path, text)
    r = request(t, doc["id"])
    d = detail(t, r["id"], include_text="true")
    assert d["status"] == "available", d
    assert d["language"] == "en" and d["analyzed_words"] >= 300
    assert d["model"][0]["name"] == "TEST-FIXTURE-aidetect"
    assert d["summary"]["document_indication"] == "ai_consistent_passages_found"
    raw = t.get(f"/api/v1/documents/{doc['id']}/text?offset=0&length=100000").json()["text"]
    flagged = [w for w in d["windows"] if w["label"] == "ai_consistent"]
    assert flagged and all("zqxjmarker" in w["text"] for w in flagged)
    for w in d["windows"]:
        assert raw[w["start_offset"]:w["end_offset"]] == w["text"]
        assert 0 <= w["probability"] <= 1
    assert not any("zqxjmarker" in w["text"] for w in d["windows"] if w["label"] == "not_flagged")
    run = db.get(AnalysisRun, uuid.UUID(d["analysis_run_id"]))
    assert run.status == "COMPLETED" and run.engine == "ai_writing"
    assert run.result_summary["ai_writing_result_id"] == d["id"] and run.model_id == fixture_model.id
    # windows are not returned in the list view, text only on request
    lst = t.get(f"/api/v1/documents/{doc['id']}/ai-writing").json()["items"]
    assert lst[0]["id"] == d["id"] and lst[0]["windows"] is None
    assert all(w["text"] is None for w in detail(t, r["id"])["windows"])


def test_job_records_real_stages(world, make_client, tmp_path, fixture_model):
    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(500))
    r = request(t, doc["id"])
    job = t.get(f"/api/v1/jobs/{r['job_id']}").json()
    assert job["status"] == "COMPLETED" and job["job_type"] == "AI_WRITING_ANALYSIS"
    assert [s["stage"] for s in job["stages"]] == ["RETRIEVE_TEXT", "SELECT_UNITS", "LOAD_MODELS", "ANALYZE",
                                                   "PERSIST"]


def test_greek_document_is_insufficient_data(world, make_client, tmp_path, db, fixture_model):
    from ag_core.models import AiWindowPrediction

    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, GREEK * 12)
    d = detail(t, request(t, doc["id"])["id"])
    assert d["status"] == "insufficient_data" and d["reason_code"] == "LANGUAGE_NOT_VALIDATED"
    assert d["language"] == "el" and d["summary"] is None and d["model"] is None
    assert d["windows"] and all(w["label"] == "excluded" and w["probability"] is None for w in d["windows"])
    n = db.execute(select(func.count()).select_from(AiWindowPrediction).where(
        AiWindowPrediction.probability.is_not(None))).scalar()
    assert n == 0
    runs = [x for x in t.get(f"/api/v1/documents/{doc['id']}/analyses").json()["runs"] if x["engine"] == "ai_writing"]
    assert runs[0]["status"] == "NOT_ELIGIBLE" and runs[0]["status_reason"] == "LANGUAGE_NOT_VALIDATED"
    assert runs[0]["result_summary"] is None


def test_short_document_is_text_too_short(world, make_client, tmp_path, fixture_model):
    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(150))
    d = detail(t, request(t, doc["id"])["id"])
    assert d["status"] == "text_too_short" and d["summary"] is None and d["windows"] == []


def test_unsupported_language_document(world, make_client, tmp_path, fixture_model):
    t = make_client("teacher.a@example.test")
    fr = ("Les étudiants rédigent des dissertations attentives sur l'histoire et la culture chaque semestre. "
          "Les enseignants lisent chaque brouillon avec patience et attention particulière.\n\n") * 20
    doc = submit(t, tmp_path, fr)
    d = detail(t, request(t, doc["id"])["id"])
    assert d["status"] == "unsupported_language" and d["summary"] is None


def test_analyses_endpoint_queues_ai_writing_when_available(world, make_client, tmp_path, fixture_model):
    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(500))
    out = t.post(f"/api/v1/documents/{doc['id']}/analyses", json={"engines": ["ai_writing"]}).json()
    assert {e["engine"]: e["code"] for e in out["engines"]}["ai_writing"] == "AI_WRITING_AVAILABLE"
    assert len(out["ai_writing_result_ids"]) == 1
    d = detail(t, out["ai_writing_result_ids"][0])
    assert d["status"] == "available" and d["summary"]["document_indication"] == "no_ai_consistent_passages"
    assert out["similarity_run_ids"] == []  # independent of the similarity engine


def test_capabilities_report_the_ai_engine(world, make_client, fixture_model):
    t = make_client("teacher.a@example.test")
    caps = {c["code"]: c for c in t.get("/api/v1/system/capabilities").json()}
    assert caps["AI_WRITING_AVAILABLE"]["available"] is True
    assert "insufficient" in caps["AI_WRITING_AVAILABLE"]["detail"]


# ----------------------------------------------------------------------------- failures


def test_artifact_changed_after_registration_is_model_unavailable(world, make_client, tmp_path, model_dir,
                                                                  fixture_model):
    build_fixture_artifact(model_dir / "fixture-en.json.gz", bias=-2.0)  # tampered: checksum differs
    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(500))
    d = detail(t, request(t, doc["id"])["id"])
    assert d["status"] == "model_unavailable" and d["reason_code"] == "MODEL_ARTIFACT_CHECKSUM_MISMATCH"
    assert d["summary"] is None and d["windows"] == []


def test_withdrawn_model_stops_running(world, make_client, tmp_path, db, fixture_model):
    from ag_core.services.ai_writing import withdraw_model

    withdraw_model(db, fixture_model.name, fixture_model.version)
    db.commit()
    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(500))
    assert request(t, doc["id"])["status"] == "model_unavailable"


def test_unprocessed_document_conflict(world, make_client, tmp_path, monkeypatch, fixture_model):
    from ag_core.config import get_settings

    monkeypatch.setattr(get_settings(), "job_dispatch", "none")
    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(500))
    r = t.post(f"/api/v1/documents/{doc['id']}/ai-writing")
    assert r.status_code == 409 and r.json()["error"]["code"] == "DOCUMENT_NOT_PROCESSED"


def test_cancelled_job_marks_result_cancelled(world, make_client, tmp_path, monkeypatch, db, fixture_model):
    from ag_core.config import get_settings
    from ag_core.models import AiWritingResult

    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(500))
    monkeypatch.setattr(get_settings(), "job_dispatch", "none")
    r = request(t, doc["id"])
    assert r["status"] == "queued"
    assert t.post(f"/api/v1/jobs/{r['job_id']}/cancel").status_code == 200
    from ag_core.services.jobs import run_job
    run_job(uuid.UUID(r["job_id"]))
    db.expire_all()
    row = db.get(AiWritingResult, uuid.UUID(r["id"]))
    assert row.status == "cancelled" and row.summary is None


# ----------------------------------------------------------------------------- authorization / deletion


def test_idor_results_are_scoped(world, make_client, tmp_path, fixture_model):
    t = make_client("teacher.a@example.test")
    other = make_client("teacher.b@example.test")  # another institution
    peer = make_client("teacher.a2@example.test")  # same institution, not the owner
    doc = submit(t, tmp_path, prose_words(500))
    r = request(t, doc["id"])
    for c in (other, peer):
        assert c.get(f"/api/v1/ai-writing/results/{r['id']}").status_code == 404
        assert c.get(f"/api/v1/documents/{doc['id']}/ai-writing").status_code == 404
        assert c.post(f"/api/v1/documents/{doc['id']}/ai-writing").status_code == 404
    assert t.get(f"/api/v1/ai-writing/results/{uuid.uuid4()}").status_code == 404
    assert make_client().get(f"/api/v1/ai-writing/results/{r['id']}").status_code == 401


def test_deleting_document_deletes_ai_results(world, make_client, tmp_path, db, fixture_model):
    from ag_core.models import AiWindowPrediction, AiWritingResult

    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(400) + "\n\n" + marker_paragraph(200))
    request(t, doc["id"])
    assert db.execute(select(func.count()).select_from(AiWindowPrediction)).scalar() > 0
    assert t.delete(f"/api/v1/documents/{doc['id']}").status_code == 204
    db.expire_all()
    assert db.execute(select(func.count()).select_from(AiWritingResult)).scalar() == 0
    assert db.execute(select(func.count()).select_from(AiWindowPrediction)).scalar() == 0


def test_audit_details_carry_no_text(world, make_client, tmp_path, db, fixture_model):
    from ag_core.models import AuditEvent

    t = make_client("teacher.a@example.test")
    doc = submit(t, tmp_path, prose_words(400) + "\n\n" + marker_paragraph(200))
    request(t, doc["id"])
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "ai_writing.request")).scalars().all()
    assert ev and all("zqxjmarker" not in str(e.details) and "students" not in str(e.details) for e in ev)
