"""Phase 4 integration tests: overview counts, preferences, private teacher reviews, report
exports (JSON/CSV/PDF), bulk export, administrative views, the AI low-range reporting policy,
authorization (IDOR) and deletion cascade.

AI models here are TEST FIXTURES (tests/fixtures/ai_models.py); nothing measures detection quality."""

from __future__ import annotations

import io
import json
import uuid

import pytest
from sqlalchemy import func, select

from tests.fixtures import similarity_corpus as C
from tests.fixtures.ai_models import build_fixture_artifact, fixture_report, marker_paragraph
from tests.fixtures.builders import prose_words

pytestmark = pytest.mark.integration

GREEK_TITLE = "Εργασία για την ακαδημαϊκή ακεραιότητα"


def submit(api, tmp_path, text, **fields):
    p = tmp_path / f"sub-{uuid.uuid4().hex[:8]}.txt"
    p.write_text(text + f"\n\nreference {uuid.uuid4().hex}", encoding="utf-8")  # unique: no duplicate rejection
    r = api.upload(p, mime="text/plain", **fields)
    assert r.status_code == 201, r.text
    return r.json()


def mk_repo(api, name="Refs"):
    r = api.post("/api/v1/repositories", json={"name": name, "repository_type": "institution_owned",
                                               "scope": "institution"})
    assert r.status_code == 201, r.text
    return r.json()


def add_src(api, rid, tmp_path, name, text, title):
    p = tmp_path / f"src-{name}-{uuid.uuid4().hex[:6]}.txt"
    p.write_text(text, encoding="utf-8")
    with open(p, "rb") as fh:
        r = api.post(f"/api/v1/repositories/{rid}/sources", files={"file": (p.name, fh, "text/plain")},
                     data={"title": title})
    assert r.status_code == 201, r.text
    return r.json()


# ----------------------------------------------------------------------------- overview


def test_overview_counts_only_documents_in_scope(world, make_client, tmp_path):
    ta, tb = make_client("teacher.a@example.test"), make_client("teacher.b@example.test")
    admin = make_client("admin.a@example.test")
    submit(ta, tmp_path, prose_words(120))
    submit(ta, tmp_path, prose_words(130))
    submit(tb, tmp_path, prose_words(140))
    oa = ta.get("/api/v1/overview").json()
    assert oa["documents"]["total"] == 2 and oa["documents"]["processed"] == 2
    assert [d["title"] for d in oa["recent_documents"]] and len(oa["recent_documents"]) == 2
    ob = tb.get("/api/v1/overview").json()
    assert ob["documents"]["total"] == 1
    # an institution admin sees the institution's documents, never another institution's
    assert admin.get("/api/v1/overview").json()["documents"]["total"] == 2
    caps = {c["code"] for c in oa["capabilities"]}
    assert "AI_MODEL_UNAVAILABLE" in caps
    # no scores or rankings in the overview
    flat = json.dumps(oa)
    assert "similarity_percent" not in flat and "score" not in flat


def test_overview_filters_and_out_of_scope_classroom(world, make_client, tmp_path):
    ta, tb = make_client("teacher.a@example.test"), make_client("teacher.b@example.test")
    c = ta.post("/api/v1/classrooms", json={"name": "Ιστορία Β1"}).json()
    submit(ta, tmp_path, prose_words(120), classroom_id=c["id"])
    submit(ta, tmp_path, prose_words(120))
    assert ta.get(f"/api/v1/overview?classroom_id={c['id']}").json()["documents"]["total"] == 1
    assert ta.get("/api/v1/overview?from=2999-01-01T00:00:00Z").json()["documents"]["total"] == 0
    r = tb.get(f"/api/v1/overview?classroom_id={c['id']}")
    assert r.status_code == 404


# ----------------------------------------------------------------------------- preferences


def test_preferences_persist_and_validate(world, make_client, tmp_path):
    t, admin = make_client("teacher.a@example.test"), make_client("admin.a@example.test")
    assert t.get("/api/v1/me/preferences").json()["theme"] == "system"
    repo = mk_repo(admin)
    r = t.put("/api/v1/me/preferences", json={"theme": "dark", "default_analyses": ["similarity", "integrity"],
                                              "default_repository_ids": [repo["id"]]})
    assert r.status_code == 200, r.text
    again = t.get("/api/v1/me/preferences").json()
    assert again["theme"] == "dark" and again["default_analyses"] == ["similarity", "integrity"]
    assert again["default_repository_ids"] == [repo["id"]]
    # a repository of another institution cannot be stored
    tb = make_client("teacher.b@example.test")
    assert tb.put("/api/v1/me/preferences", json={"default_repository_ids": [repo["id"]]}).status_code == 422
    assert t.put("/api/v1/me/preferences", json={"theme": "neon"}).status_code == 422
    assert t.put("/api/v1/me/preferences", json={"default_analyses": ["vibes"]}).status_code == 422


def test_retention_preference_sets_document_retention(world, make_client, tmp_path):
    t = make_client("teacher.a@example.test")
    assert submit(t, tmp_path, prose_words(120))["retention_until"] is None
    assert t.put("/api/v1/me/preferences", json={"default_retention_days": 30}).status_code == 200
    doc = submit(t, tmp_path, prose_words(121))
    assert doc["retention_until"] is not None
    from datetime import UTC, datetime, timedelta
    until = datetime.fromisoformat(doc["retention_until"])
    assert timedelta(days=29) < until - datetime.now(UTC) <= timedelta(days=30)


# ----------------------------------------------------------------------------- reviews


def test_review_is_private_to_its_author_and_cascades_on_delete(world, make_client, tmp_path, db):
    from ag_core.models import TeacherReview, TeacherReviewEntry

    t, admin = make_client("teacher.a@example.test"), make_client("admin.a@example.test")
    doc = submit(t, tmp_path, "Η εργασία ξεκινά εδώ. " + prose_words(150))
    base = f"/api/v1/documents/{doc['id']}/review"
    assert t.get(base).json()["status"] == "not_reviewed"
    r = t.post(f"{base}/entries", json={"kind": "note", "body": "Έλεγχος παραπομπών στην ενότητα 2",
                                        "engine": "similarity", "start_offset": 0, "end_offset": 7})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "in_review" and r.json()["entries"][0]["body"].startswith("Έλεγχος")
    r = t.post(f"{base}/entries", json={"kind": "clarification_request", "body": "Ask about section 2"})
    assert r.json()["status"] == "clarification_requested"
    assert t.put(base, json={"status": "reviewed"}).json()["status"] == "reviewed"
    # another reviewer with access sees only their own (empty) review
    other = admin.get(base).json()
    assert other["status"] == "not_reviewed" and other["entries"] == []
    # out-of-range offsets and unknown kinds are rejected
    assert t.post(f"{base}/entries", json={"kind": "note", "body": "x", "start_offset": 0,
                                           "end_offset": 10_000_000}).status_code == 422
    assert t.post(f"{base}/entries", json={"kind": "verdict", "body": "x"}).status_code == 422
    entry_id = t.get(base).json()["entries"][0]["id"]
    # the author can delete their note; nobody else can address it
    assert admin.delete(f"{base}/entries/{entry_id}").status_code == 404
    assert t.delete(f"{base}/entries/{entry_id}").status_code == 204
    # review bodies never reach the audit trail
    from ag_core.models import AuditEvent
    for ev in db.execute(select(AuditEvent).where(AuditEvent.action.like("review.%"))).scalars():
        assert "Έλεγχος" not in json.dumps(ev.details) and "body" not in ev.details
    assert t.delete(f"/api/v1/documents/{doc['id']}").status_code == 204
    db.expire_all()
    assert db.execute(select(func.count()).select_from(TeacherReview)).scalar() == 0
    assert db.execute(select(func.count()).select_from(TeacherReviewEntry)).scalar() == 0


def test_review_idor(world, make_client, tmp_path):
    ta, tb = make_client("teacher.a@example.test"), make_client("teacher.b@example.test")
    ta2 = make_client("teacher.a2@example.test")
    doc = submit(ta, tmp_path, prose_words(130))
    base = f"/api/v1/documents/{doc['id']}/review"
    for api in (tb, ta2):  # other institution; same institution but no access to the document
        assert api.get(base).status_code == 404
        assert api.put(base, json={"status": "reviewed"}).status_code == 404
        assert api.post(f"{base}/entries", json={"kind": "note", "body": "x"}).status_code == 404
    assert ta.get(f"/api/v1/documents/{uuid.uuid4()}/review").status_code == 404


# ----------------------------------------------------------------------------- exports


@pytest.fixture
def sim_setup(world, make_client, tmp_path):
    admin, teacher = make_client("admin.a@example.test"), make_client("teacher.a@example.test")
    repo = mk_repo(admin)
    src = add_src(admin, repo["id"], tmp_path, "rivers", C.EN["rivers"], "Rivers")
    text, span, n = C.insert_passage(C.FILLER_EN, C.EN["rivers"], 10, 30, 20)
    doc = submit(teacher, tmp_path, text, title=GREEK_TITLE)
    run = teacher.post(f"/api/v1/documents/{doc['id']}/similarity", json={}).json()
    assert run["status"] == "COMPLETED"
    return {"admin": admin, "teacher": teacher, "doc": doc, "run": run, "src": src, "span": span, "text": text,
            "repo": repo}


def test_json_export_keeps_engines_separate_and_matches_stored_results(sim_setup):
    t, doc, run = sim_setup["teacher"], sim_setup["doc"], sim_setup["run"]
    t.post(f"/api/v1/documents/{doc['id']}/ai-writing")
    r = t.get(f"/api/v1/documents/{doc['id']}/export?format=json")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert "attachment" in r.headers["content-disposition"]
    b = r.json()
    assert b["document"]["title"] == GREEK_TITLE
    assert b["similarity"]["filtered_similarity_percent"] == run["report"]["filtered_similarity"]
    assert b["similarity"]["matches"][0]["document_offsets"] == list(sim_setup["span"])
    assert b["similarity"]["sources"][0]["title"] == "Rivers"
    assert b["ai_writing"]["status"] == "model_unavailable" and b["ai_writing"]["summary"] is None
    assert b["translated_similarity"]["status"] == "unavailable"
    assert b["integrity"]["status"] == "not_run"
    assert "review" not in b
    assert "combined" not in json.dumps(b).lower().replace("never combined", "")


def test_csv_export_neutralises_formulas_and_includes_review_only_on_request(sim_setup, make_client, tmp_path):
    t = sim_setup["teacher"]
    doc = submit(t, tmp_path, prose_words(130), title="=HYPERLINK(\"http://x\")")
    t.post(f"/api/v1/documents/{doc['id']}/review/entries", json={"kind": "note", "body": "@SUM(A1) private"})
    r = t.get(f"/api/v1/documents/{doc['id']}/export?format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    body = r.content.decode("utf-8-sig")
    assert "'=HYPERLINK" in body and "\n=HYPERLINK" not in body and ",=HYPERLINK" not in body
    assert "private" not in body
    with_review = t.get(f"/api/v1/documents/{doc['id']}/export?format=csv&include_review=true").content.decode(
        "utf-8-sig")
    assert "'@SUM(A1) private" in with_review


def test_pdf_export_renders_greek_text(sim_setup):
    from pdfminer.high_level import extract_text

    t, doc = sim_setup["teacher"], sim_setup["doc"]
    r = t.get(f"/api/v1/documents/{doc['id']}/export?format=pdf&language=el")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    text = extract_text(io.BytesIO(r.content))
    assert "Αναφορά ανάλυσης" in text and GREEK_TITLE in text and "Ομοιότητα" in text
    en = extract_text(io.BytesIO(t.get(f"/api/v1/documents/{doc['id']}/export?format=pdf").content))
    assert "Analysis report" in en
    # the interface language changes labels only, never results
    pct = f"{sim_setup['run']['report']['filtered_similarity']:.2f}%"
    assert pct in text and pct in en


def test_export_redacts_source_passages_the_viewer_cannot_see(world, make_client, tmp_path):
    admin, teacher = make_client("admin.a@example.test"), make_client("teacher.a@example.test")
    r = admin.post("/api/v1/repositories", json={"name": "Restricted", "repository_type": "institution_owned",
                                                 "scope": "institution", "passage_visibility": "match_only"})
    assert r.status_code == 201, r.text
    add_src(admin, r.json()["id"], tmp_path, "rivers", C.EN["rivers"], "Rivers")
    text, _, _ = C.insert_passage(C.FILLER_EN, C.EN["rivers"], 10, 30, 20)
    doc = submit(teacher, tmp_path, text)
    teacher.post(f"/api/v1/documents/{doc['id']}/similarity", json={})
    m = teacher.get(f"/api/v1/documents/{doc['id']}/export?format=json").json()["similarity"]["matches"][0]
    assert m["source_passage"] is None and m["source_passage_redacted"] is True
    assert m["document_passage"]


def test_export_and_bulk_export_idor(sim_setup, make_client, tmp_path):
    tb = make_client("teacher.b@example.test")
    doc = sim_setup["doc"]
    for fmt in ("json", "csv", "pdf"):
        assert tb.get(f"/api/v1/documents/{doc['id']}/export?format={fmt}").status_code == 404
    own = submit(tb, tmp_path, prose_words(130))
    r = tb.post("/api/v1/exports/documents", json={"document_ids": [own["id"], doc["id"]], "format": "csv"})
    assert r.status_code == 404
    ok = tb.post("/api/v1/exports/documents", json={"document_ids": [own["id"]], "format": "json"})
    assert ok.status_code == 200 and ok.json()["items"][0]["document_id"] == own["id"]
    t = sim_setup["teacher"]
    r = t.post("/api/v1/exports/documents", json={"document_ids": [doc["id"]], "format": "csv"})
    lines = r.content.decode("utf-8-sig").strip().splitlines()
    assert lines[0].startswith("document_id,title") and len(lines) == 2 and GREEK_TITLE in lines[1]


# ----------------------------------------------------------------------------- admin views


def test_audit_events_are_scoped_to_administrators(world, make_client, tmp_path):
    ta, admin_a = make_client("teacher.a@example.test"), make_client("admin.a@example.test")
    tb, root = make_client("teacher.b@example.test"), make_client("root@example.test")
    submit(ta, tmp_path, prose_words(120))
    submit(tb, tmp_path, prose_words(120))
    assert ta.get("/api/v1/admin/audit-events").status_code == 403
    a = admin_a.get("/api/v1/admin/audit-events?action=document").json()
    assert a["total"] >= 1 and all(e["institution_id"] == str(world.inst_a.id) for e in a["items"])
    assert admin_a.get(f"/api/v1/admin/audit-events?institution_id={world.inst_b.id}").status_code == 404
    everything = root.get("/api/v1/admin/audit-events?action=document.create").json()
    assert {e["institution_id"] for e in everything["items"]} == {str(world.inst_a.id), str(world.inst_b.id)}


def test_model_registry_views_and_restricted_status_change(world, make_client, db, tmp_path, monkeypatch):
    from ag_ai_detection.model import clear_cache
    from ag_core.config import get_settings
    from ag_core.services.ai_writing import register_model

    d = tmp_path / "models"
    d.mkdir()
    monkeypatch.setattr(get_settings(), "ai_model_dir", str(d))
    clear_cache()
    path = d / "fixture-en.json.gz"
    build_fixture_artifact(path)
    entry = register_model(db, path.name, fixture_report(path))
    db.commit()
    t, root, admin = make_client("teacher.a@example.test"), make_client("root@example.test"), make_client(
        "admin.a@example.test")
    models = t.get("/api/v1/models").json()
    assert [m["name"] for m in models] == ["TEST-FIXTURE-aidetect"] and "evaluation" not in models[0] or \
        models[0]["evaluation"] is None
    card = t.get(f"/api/v1/models/{entry.id}").json()
    assert card["status"] == "validated" and card["evaluation"]["criteria"]
    assert t.get(f"/api/v1/models/{uuid.uuid4()}").status_code == 404
    assert admin.patch(f"/api/v1/admin/models/{entry.id}", json={"status": "withdrawn"}).status_code == 403
    assert root.patch(f"/api/v1/admin/models/{entry.id}", json={"status": "validated"}).status_code == 422
    r = root.patch(f"/api/v1/admin/models/{entry.id}", json={"status": "withdrawn"})
    assert r.status_code == 200 and r.json()["status"] == "withdrawn"
    caps = {c["code"] for c in t.get("/api/v1/system/capabilities").json()}
    assert "AI_MODEL_UNAVAILABLE" in caps
    clear_cache()


def test_retention_view_is_member_scoped(world, make_client):
    ta, tb = make_client("teacher.a@example.test"), make_client("teacher.b@example.test")
    r = ta.get(f"/api/v1/institutions/{world.inst_a.id}/retention")
    assert r.status_code == 200 and r.json()["external_transmission_enabled"] is False
    assert tb.get(f"/api/v1/institutions/{world.inst_a.id}/retention").status_code == 404


# ----------------------------------------------------------------------------- AI reporting policy


def test_low_range_ai_results_are_hidden_from_teachers_but_not_admins(world, make_client, tmp_path, db,
                                                                      monkeypatch):
    from ag_ai_detection.model import clear_cache
    from ag_core.config import get_settings
    from ag_core.services.ai_writing import register_model

    d = tmp_path / "models"
    d.mkdir()
    monkeypatch.setattr(get_settings(), "ai_model_dir", str(d))
    clear_cache()
    path = d / "fixture-en.json.gz"
    build_fixture_artifact(path)
    register_model(db, path.name, fixture_report(path))
    db.commit()

    t, admin = make_client("teacher.a@example.test"), make_client("admin.a@example.test")
    text = prose_words(900) + "\n\n" + marker_paragraph(120) + "\n\n" + prose_words(300)
    doc = submit(t, tmp_path, text)
    res = t.post(f"/api/v1/documents/{doc['id']}/ai-writing").json()
    full = admin.get(f"/api/v1/ai-writing/results/{res['id']}?include_text=true").json()
    assert full["status"] == "available" and not full["suppressed"]
    share = full["summary"]["ai_consistent_word_share"] * 100
    assert 0 < share < 50

    monkeypatch.setattr(get_settings(), "ai_report_suppress_below_percent", 50.0)
    hidden = t.get(f"/api/v1/ai-writing/results/{res['id']}?include_text=true").json()
    assert hidden["suppressed"] is True
    assert hidden["summary"]["document_indication"] == "below_reporting_threshold"
    raw = json.dumps(hidden)
    assert "ai_consistent_word_share" not in raw and "zqxjmarker" not in raw
    assert all(w["probability"] is None and w["label"] in ("not_reported", "excluded") for w in hidden["windows"])
    listed = t.get(f"/api/v1/documents/{doc['id']}/ai-writing").json()["items"][0]
    assert listed["suppressed"] and "ai_consistent_word_share" not in json.dumps(listed)
    exported = t.get(f"/api/v1/documents/{doc['id']}/export?format=json").json()["ai_writing"]
    assert exported["suppressed"] and exported["flagged_passages"] == []
    assert "ai_consistent_word_share" not in json.dumps(exported)
    # an institution admin still sees the full result
    assert admin.get(f"/api/v1/ai-writing/results/{res['id']}").json()["suppressed"] is False
    # above the threshold nothing is hidden
    monkeypatch.setattr(get_settings(), "ai_report_suppress_below_percent", share / 2)
    assert t.get(f"/api/v1/ai-writing/results/{res['id']}").json()["suppressed"] is False
    clear_cache()
