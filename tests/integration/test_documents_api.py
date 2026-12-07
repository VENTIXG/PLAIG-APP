"""Full-stack document ingestion through the HTTP API (real DB, real storage, real extraction)."""

import os

import pytest
from ag_core.models import AuditEvent, DocumentText, DocumentVersion
from sqlalchemy import select, update

from tests.fixtures import builders as B

pytestmark = pytest.mark.integration

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _upload_ok(api, path, mime, **fields):
    r = api.upload(path, mime=mime, **fields)
    assert r.status_code == 201, r.text
    return r.json()


def _text(api, doc_id):
    r = api.get(f"/api/v1/documents/{doc_id}/text")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("name,mime,expect", [
    ("greek_english.pdf", "application/pdf", "Η τεχνητή νοημοσύνη επηρεάζει"),
    ("rich.docx", DOCX, "Εισαγωγή"),
    ("english.txt", "text/plain", "Academic integrity depends on trust"),
    ("greek_cp1253.txt", "text/plain", "ΣΥΜΠΕΡΑΣΜΑΤΑ"),
    ("greek.rtf", "application/rtf", "Καλημέρα κόσμε"),
])
def test_upload_each_format_end_to_end(world, make_client, fx, name, mime, expect):
    api = make_client("teacher.a@example.test")
    doc = _upload_ok(api, fx(name), mime, title=f"Test {name}")
    assert doc["job"]["status"] == "COMPLETED", doc["job"]
    assert doc["job"]["progress"] == {"stages_completed": 5, "stages_total": 5, "fraction": 1.0,
                                      "current_stage": None}
    assert [s["stage"] for s in doc["job"]["stages"]] == ["VALIDATE", "EXTRACT", "STRUCTURE", "QUALIFY", "PERSIST"]
    v = doc["version"]
    assert v["processing_status"] == "processed" and v["word_count"] > 0
    assert len(v["sha256"]) == 64
    text = _text(api, doc["id"])
    assert expect in text["text"]
    blocks = api.get(f"/api/v1/documents/{doc['id']}/blocks").json()
    assert blocks["total"] > 0
    full = text["text"]
    for b in blocks["items"]:  # original offsets are preserved end-to-end
        assert full[b["start_offset"]:b["end_offset"]] == b["text"]
    sents = api.get(f"/api/v1/documents/{doc['id']}/sentences").json()
    assert sents["total"] > 0
    for s in sents["items"]:
        assert full[s["start_offset"]:s["end_offset"]].strip()


def test_greek_pdf_language_and_mixed_detection(world, make_client, fx):
    api = make_client("teacher.a@example.test")
    doc = _upload_ok(api, fx("greek_english.pdf"), "application/pdf")
    lang = doc["version"]["language"]
    assert lang["primary_language"] == "el" and lang["is_mixed"] is True
    assert set(lang["distribution"]) >= {"el", "en"}


def test_original_file_preserved_byte_for_byte(world, make_client, fx, db):
    api = make_client("teacher.a@example.test")
    path = fx("rich.docx")
    doc = _upload_ok(api, path, DOCX, title="Unicode Εργασία")
    r = api.get(f"/api/v1/documents/{doc['id']}/original")
    assert r.status_code == 200
    assert r.content == path.read_bytes()
    assert "filename*=UTF-8''" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_unicode_filename(world, make_client, fx):
    api = make_client("teacher.a@example.test")
    doc = _upload_ok(api, fx("english.txt"), "text/plain")
    r = api.upload(fx("greek_bom.txt"), filename="Εργασία «τελική» ../../x.txt", mime="text/plain")
    assert r.status_code == 201, r.text
    assert r.json()["version"]["original_filename"] == "x.txt"
    r2 = api.upload(fx("greek_cp1253.txt"), filename="Τελική εργασία φοιτητή.txt", mime="text/plain")
    assert r2.json()["version"]["original_filename"] == "Τελική εργασία φοιτητή.txt"
    assert doc


def test_pasted_text(world, make_client):
    api = make_client("teacher.a@example.test")
    text = "\n\n".join(B.GREEK_PARAGRAPHS)
    r = api.post("/api/v1/documents/paste", json={"text": text, "title": "Επικόλληση"})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["source_type"] == "paste" and doc["version"]["detected_format"] == "paste"
    assert doc["job"]["status"] == "COMPLETED"
    assert _text(api, doc["id"])["text"] == text


def test_invalid_file_signature_rejected(world, make_client, fx):
    api = make_client("teacher.a@example.test")
    r = api.upload(fx("fake.pdf"), mime="application/pdf")
    assert r.status_code == 415 and r.json()["error"]["code"] == "EXTENSION_MISMATCH"
    r = api.upload(fx("image.png"), filename="photo.pdf", mime="application/pdf")
    assert r.status_code == 415 and r.json()["error"]["code"] == "UNSUPPORTED_FORMAT"
    r = api.upload(fx("greek_english.pdf"), mime="image/png")
    assert r.status_code == 415 and r.json()["error"]["code"] == "MIME_MISMATCH"


def test_oversized_upload_rejected_and_not_stored(world, make_client, tmp_path, monkeypatch):
    from ag_core.config import get_settings
    from ag_core.storage import get_storage

    monkeypatch.setattr(get_settings(), "max_upload_bytes", 10_000)
    big = tmp_path / "big.txt"
    big.write_text("word " * 50_000)
    api = make_client("teacher.a@example.test")
    staging = get_storage().staging_dir()
    before = set(os.listdir(staging))
    r = api.upload(big, mime="text/plain")
    assert r.status_code == 413 and r.json()["error"]["code"] == "FILE_TOO_LARGE"
    assert set(os.listdir(staging)) == before  # temporary file cleaned up
    assert api.get("/api/v1/documents").json()["total"] == 0


def test_empty_upload_rejected(world, make_client, tmp_path):
    p = tmp_path / "empty.txt"
    p.write_bytes(b"")
    r = make_client("teacher.a@example.test").upload(p, mime="text/plain")
    assert r.status_code == 415 and r.json()["error"]["code"] == "EMPTY_FILE"


def test_malformed_document_fails_job_with_structured_error(world, make_client, fx):
    api = make_client("teacher.a@example.test")
    doc = _upload_ok(api, fx("truncated.pdf"), "application/pdf")
    job = doc["job"]
    assert job["status"] == "FAILED"
    assert job["error"]["code"] == "MALFORMED_DOCUMENT" and job["error"]["retryable"] is False
    assert doc["version"]["processing_status"] == "failed"
    r = api.get(f"/api/v1/documents/{doc['id']}/text")
    assert r.status_code == 404 and r.json()["error"]["code"] == "TEXT_NOT_AVAILABLE"


def test_password_protected_pdf(world, make_client, fx):
    doc = _upload_ok(make_client("teacher.a@example.test"), fx("encrypted.pdf"), "application/pdf")
    assert doc["job"]["status"] == "FAILED" and doc["job"]["error"]["code"] == "PASSWORD_PROTECTED"


def test_scanned_pdf_without_ocr_is_not_reported_as_analysed(world, make_client, fx, monkeypatch):
    from ag_core.config import get_settings

    monkeypatch.setattr(get_settings(), "ocr_command", "/nonexistent/tesseract")
    api = make_client("teacher.a@example.test")
    doc = _upload_ok(api, fx("scanned.pdf"), "application/pdf")
    assert doc["job"]["status"] == "FAILED" and doc["job"]["error"]["code"] == "NO_EXTRACTABLE_TEXT"
    assert "OCR_UNAVAILABLE" in {w["code"] for w in doc["version"]["warnings"]}
    assert doc["version"]["word_count"] == 0

    doc2 = _upload_ok(api, fx("scanned_plus_text.pdf"), "application/pdf")
    assert doc2["job"]["status"] == "PARTIAL"
    assert doc2["version"]["processing_status"] == "partial"
    warns = [w for w in doc2["version"]["warnings"] if w["code"] == "OCR_UNAVAILABLE"]
    assert warns and warns[0]["page"] == 1


def test_duplicate_upload_detection(world, make_client, fx):
    api = make_client("teacher.a@example.test")
    first = _upload_ok(api, fx("english.txt"), "text/plain")
    r = api.upload(fx("english.txt"), mime="text/plain")
    assert r.status_code == 409 and r.json()["error"]["code"] == "DUPLICATE_DOCUMENT"
    assert r.json()["error"]["details"]["existing_document_id"] == first["id"]
    second = _upload_ok(api, fx("english.txt"), "text/plain", allow_duplicate="true")
    assert second["duplicate_of_document_id"] == first["id"]
    # another teacher's identical upload is not revealed as a duplicate
    other = make_client("teacher.a2@example.test")
    assert other.upload(fx("english.txt"), mime="text/plain").status_code == 201


def test_qualification_endpoint_and_boundaries(world, make_client, fx):
    api = make_client("teacher.a@example.test")
    doc = _upload_ok(api, fx("prose_300.txt"), "text/plain")
    q = api.get(f"/api/v1/documents/{doc['id']}/qualification").json()
    assert q["status"] == "QUALIFIES" and q["qualifying_word_count"] == 300 and q["eligible"] is True
    r = api.post("/api/v1/documents/paste", json={"text": B.prose_words(299)})
    q2 = api.get(f"/api/v1/documents/{r.json()['id']}/qualification").json()
    assert q2["status"] == "INSUFFICIENT_QUALIFYING_TEXT" and q2["eligible"] is False


def test_document_deletion_removes_everything(world, make_client, fx, db):
    from ag_core.storage import get_storage

    api = make_client("teacher.a@example.test")
    doc = _upload_ok(api, fx("rich.docx"), DOCX)
    v = db.execute(select(DocumentVersion).where(DocumentVersion.document_id == doc["id"])).scalar_one()
    key, vid = v.storage_key, v.id
    assert get_storage().exists(key) and db.get(DocumentText, vid) is not None
    r = api.delete(f"/api/v1/documents/{doc['id']}")
    assert r.status_code == 204
    db.expire_all()
    assert not get_storage().exists(key)
    assert db.get(DocumentVersion, vid) is None and db.get(DocumentText, vid) is None
    for table in ("document_blocks", "document_sentences", "qualifying_assessments", "analysis_jobs"):
        from sqlalchemy import text

        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0  # noqa: S608
    assert api.get(f"/api/v1/documents/{doc['id']}").status_code == 404
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "document.delete")).scalar_one()
    assert ev.target_id == doc["id"]


def test_only_authorised_users_can_delete(world, make_client, fx, db):
    owner = make_client("teacher.a@example.test")
    c = owner.post("/api/v1/classrooms", json={"name": "Shared"}).json()
    owner.post(f"/api/v1/classrooms/{c['id']}/teachers", json={"user_id": str(world.teacher_a2.id)})
    doc = _upload_ok(owner, fx("english.txt"), "text/plain", classroom_id=c["id"])
    colleague = make_client("teacher.a2@example.test")
    assert colleague.get(f"/api/v1/documents/{doc['id']}").status_code == 200  # can view
    assert colleague.delete(f"/api/v1/documents/{doc['id']}").status_code == 403  # cannot delete
    admin = make_client("admin.a@example.test")
    assert admin.delete(f"/api/v1/documents/{doc['id']}").status_code == 204


def test_document_list_and_status(world, make_client, fx):
    api = make_client("teacher.a@example.test")
    d1 = _upload_ok(api, fx("english.txt"), "text/plain")
    _upload_ok(api, fx("greek.rtf"), "application/rtf")
    lst = api.get("/api/v1/documents?limit=1").json()
    assert lst["total"] == 2 and len(lst["items"]) == 1
    st = api.get(f"/api/v1/documents/{d1['id']}/status").json()
    assert st["status"] == "COMPLETED" and st["progress"]["fraction"] == 1.0


def test_upload_to_assignment_creates_submission(world, make_client, fx):
    api = make_client("teacher.a@example.test")
    c = api.post("/api/v1/classrooms", json={"name": "Ιστορία Α1", "code": "HIS-A1"}).json()
    a = api.post(f"/api/v1/classrooms/{c['id']}/assignments", json={"title": "Δοκίμιο 1"}).json()
    students = api.post(f"/api/v1/classrooms/{c['id']}/students", json={"count": 2}).json()
    doc = _upload_ok(api, fx("english.txt"), "text/plain", assignment_id=a["id"], student_id=students[0]["id"])
    assert doc["submission"]["assignment_id"] == a["id"] and doc["submission"]["attempt_number"] == 1
    doc2 = _upload_ok(api, fx("greek.rtf"), "application/rtf", assignment_id=a["id"], student_id=students[0]["id"])
    assert doc2["submission"]["attempt_number"] == 2
    subs = api.get(f"/api/v1/assignments/{a['id']}/submissions").json()
    assert len(subs) == 2
    assert api.get(f"/api/v1/documents?assignment_id={a['id']}").json()["total"] == 2


def test_document_text_not_written_to_logs(world, make_client, fx, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    api = make_client("teacher.a@example.test")
    secret_sentence = "Ο μυστικός κωδικός της εργασίας είναι πορτοκαλί ελέφαντας."
    api.post("/api/v1/documents/paste", json={"text": secret_sentence + " " + B.prose_words(30)})
    joined = "\n".join(r.getMessage() for r in caplog.records)
    assert "πορτοκαλί ελέφαντας" not in joined
    assert "μυστικός" not in joined


def test_retention_policy_deletes_expired_documents_only(world, make_client, fx, db):
    from datetime import timedelta

    from ag_core.models import Document, RetentionPolicy
    from ag_core.services.documents import apply_retention, purge_storage
    from ag_core.storage import get_storage

    a = make_client("teacher.a@example.test")
    b = make_client("teacher.b@example.test")
    old = _upload_ok(a, fx("english.txt"), "text/plain")
    recent = _upload_ok(a, fx("greek.rtf"), "application/rtf")
    other_inst = _upload_ok(b, fx("english.txt"), "text/plain")
    db.execute(update(Document).where(Document.id == old["id"]).values(
        created_at=Document.created_at - timedelta(days=400)))
    db.execute(update(Document).where(Document.id == other_inst["id"]).values(
        created_at=Document.created_at - timedelta(days=400)))  # no policy in institution B
    db.add(RetentionPolicy(institution_id=world.inst_a.id, name="1 year", applies_to="documents",
                           retain_days=365, action="delete", is_active=True))
    db.commit()
    key = db.execute(select(DocumentVersion.storage_key).where(DocumentVersion.document_id == old["id"])).scalar_one()

    deleted = apply_retention(db)
    db.commit()
    purge_storage()
    assert [str(x) for x in deleted] == [old["id"]]
    assert not get_storage().exists(key)
    assert a.get(f"/api/v1/documents/{old['id']}").status_code == 404
    assert a.get(f"/api/v1/documents/{recent['id']}").status_code == 200
    assert b.get(f"/api/v1/documents/{other_inst['id']}").status_code == 200
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "document.delete")).scalar_one()
    assert ev.details.get("reason") == "retention_policy" and ev.actor_user_id is None
