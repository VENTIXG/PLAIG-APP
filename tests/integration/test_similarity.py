"""Phase 2 integration tests: repositories, indexing, matching, scoring, revisions, comparisons,
authorization (IDOR, cross-institution leakage), deletion propagation and failure handling.

Ground truth for match positions is computed BY CONSTRUCTION (tests/fixtures/similarity_corpus),
never from the detector's output."""

from __future__ import annotations

import threading
import uuid

import pytest
from sqlalchemy import func, select

from tests.fixtures import similarity_corpus as C

pytestmark = pytest.mark.integration


# ----------------------------------------------------------------------------- helpers


def mk_repo(api, name="Refs", repository_type="institution_owned", scope="institution", **kw):
    r = api.post("/api/v1/repositories", json={"name": name, "repository_type": repository_type, "scope": scope, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def add_src(api, rid, tmp_path, name, text, expect=201, **meta):
    p = tmp_path / f"src-{name}-{uuid.uuid4().hex[:6]}.txt"
    p.write_text(text, encoding="utf-8")
    with open(p, "rb") as fh:
        r = api.post(f"/api/v1/repositories/{rid}/sources", files={"file": (p.name, fh, "text/plain")},
                     data={k: str(v) for k, v in meta.items()})
    assert r.status_code == expect, r.text
    return r.json()


def submit(api, tmp_path, text, **fields):
    p = tmp_path / f"sub-{uuid.uuid4().hex[:8]}.txt"
    p.write_text(text, encoding="utf-8")
    r = api.upload(p, mime="text/plain", **fields)
    assert r.status_code == 201, r.text
    return r.json()


def run(api, doc_id, expect=202, **body):
    r = api.post(f"/api/v1/documents/{doc_id}/similarity", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def matches(api, run_id, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    r = api.get(f"/api/v1/similarity/runs/{run_id}/matches?limit=500&{q}")
    assert r.status_code == 200, r.text
    return r.json()["items"]


def doc_text(api, doc_id):
    return api.get(f"/api/v1/documents/{doc_id}/text").json()["text"]


@pytest.fixture
def setup(world, make_client, tmp_path):
    admin = make_client("admin.a@example.test")
    teacher = make_client("teacher.a@example.test")
    repo = mk_repo(admin)
    srcs = {k: add_src(admin, repo["id"], tmp_path, k, v, title=k.title()) for k, v in C.EN.items()}
    srcs.update({k: add_src(admin, repo["id"], tmp_path, k, v, title=k) for k, v in C.EL.items()})
    return {"admin": admin, "teacher": teacher, "repo": repo, "srcs": srcs, "world": world, "make": make_client}


# ----------------------------------------------------------------------------- indexing


def test_sources_are_indexed_with_counts_and_fingerprints(setup, db):
    from ag_core.models import SourceFingerprint, SourceLshBand, SourceVersion

    repo = setup["admin"].get(f"/api/v1/repositories/{setup['repo']['id']}").json()
    assert repo["source_count"] == len(C.EN) + len(C.EL)
    assert repo["indexed_source_count"] == len(C.EN) + len(C.EL)
    assert repo["can_manage"] is True
    for s in setup["srcs"].values():
        assert s["latest_version"]["indexing_status"] == "indexed"
        assert s["fulltext_available"] is True
        assert s["latest_version"]["fingerprint_count"] > 0
        assert s["metadata_provenance"]["title"] == "user_supplied"
    # Greek sources use the Greek text-search configuration
    assert setup["srcs"]["elies"]["latest_version"]["search_config"] == "greek"
    assert setup["srcs"]["rivers"]["latest_version"]["search_config"] == "english"
    n_fp = db.scalar(select(func.count()).select_from(SourceFingerprint))
    assert n_fp == sum(s["latest_version"]["fingerprint_count"] for s in setup["srcs"].values())
    assert db.scalar(select(func.count()).select_from(SourceLshBand)) == 32 * len(setup["srcs"])
    stats = setup["admin"].get(f"/api/v1/repositories/{setup['repo']['id']}/stats").json()
    assert stats["versions_by_status"]["indexed"] == len(setup["srcs"])
    assert stats["fingerprints"] == n_fp and stats["distinct_hashes"] <= n_fp
    assert db.scalar(select(func.count()).select_from(SourceVersion)) == len(setup["srcs"])


def test_identical_file_is_rejected_and_identical_text_is_marked_duplicate(setup, tmp_path):
    admin, rid = setup["admin"], setup["repo"]["id"]
    p = tmp_path / "dup.txt"
    p.write_text(C.EN["rivers"], encoding="utf-8")
    # byte-identical file to an existing source
    with open(p, "rb") as fh:
        r = admin.post(f"/api/v1/repositories/{rid}/sources", files={"file": ("x.txt", fh, "text/plain")})
    assert r.status_code == 409 and r.json()["error"]["code"] == "DUPLICATE_SOURCE"
    # different bytes (case, spacing) but identical normalized text -> stored, marked duplicate, not re-indexed
    s = add_src(admin, rid, tmp_path, "rivers-upper", C.EN["rivers"].upper().replace(" ", "  "))
    assert s["latest_version"]["indexing_status"] == "duplicate"
    assert s["duplicate_of_source_id"] == setup["srcs"]["rivers"]["id"]
    assert s["latest_version"]["fingerprint_count"] == 0


def test_corrupted_and_tiny_source_files_fail_cleanly(setup, tmp_path, fx):
    admin, rid = setup["admin"], setup["repo"]["id"]
    with open(fx("corrupt.docx"), "rb") as fh:
        r = admin.post(f"/api/v1/repositories/{rid}/sources", files={
            "file": ("corrupt.docx", fh, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
    assert r.status_code == 201, r.text
    assert r.json()["latest_version"]["indexing_status"] == "failed"
    tiny = add_src(admin, rid, tmp_path, "tiny", "Only four words here.")
    assert tiny["latest_version"]["indexing_status"] == "not_indexable"
    assert tiny["latest_version"]["indexing_error"] == "BELOW_SHINGLE_LENGTH"


def test_concurrent_indexing_of_one_source_leaves_a_single_index(setup, db):
    from ag_core.models import AnalysisJob, SourceFingerprint, SourceVersion
    from ag_core.services.indexing import create_indexing_job, run_indexing_job

    sid = setup["srcs"]["printing"]["id"]
    sv = db.execute(select(SourceVersion).where(SourceVersion.source_id == uuid.UUID(sid))).scalar_one()
    expected = sv.fingerprint_count
    j1 = create_indexing_job(db, sv, setup["world"].inst_a.id, None)
    j2 = create_indexing_job(db, sv, setup["world"].inst_a.id, None)
    db.commit()
    results = []
    threads = [threading.Thread(target=lambda j=j: results.append(run_indexing_job(j.id, f"w-{j.id}")))
               for j in (j1, j2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert sorted(r.status for r in results) == ["COMPLETED", "COMPLETED"]
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(SourceFingerprint).where(
        SourceFingerprint.source_version_id == sv.id)) == expected
    assert {db.get(AnalysisJob, j.id).status for j in (j1, j2)} == {"COMPLETED"}


# ----------------------------------------------------------------------------- matching & scoring


def test_controlled_insertion_exact_offsets_and_score(setup, tmp_path):
    t = setup["teacher"]
    text, span, n = C.insert_passage(C.FILLER_EN, C.EN["rivers"], 10, 30, 20)
    doc = submit(t, tmp_path, text)
    r = run(t, doc["id"])
    assert r["status"] == "COMPLETED" and r["mode"] == "repositories"
    total_words = len(text.split())
    assert r["document_word_count"] == total_words
    rep = r["report"]
    assert rep["union_matched_word_count"] == n == 30
    assert rep["filtered_similarity"] == round(100 * n / total_words, 2)
    assert rep["raw_similarity"] == rep["filtered_similarity"]
    ms = matches(t, r["id"], include_passages="true")
    exact = [m for m in ms if m["kind"] == "exact"]
    assert len(exact) == 1
    m = exact[0]
    assert tuple(m["document_offsets"]) == span  # boundary exactly at the inserted words
    assert m["document_passage"] == text[span[0]:span[1]]
    assert m["source_id"] == setup["srcs"]["rivers"]["id"]
    assert m["source_passage"] == " ".join(C.EN["rivers"].split()[10:40])
    assert m["verification"] == "verified_identical_tokens"
    assert m["source_title"] == "Rivers"
    assert rep["clusters"][0]["primary"]["source_id"] == setup["srcs"]["rivers"]["id"]
    # the run is recorded as an analysis run with a result summary (separate from AI metrics)
    a = t.get(f"/api/v1/documents/{doc['id']}/analyses").json()
    sim = [x for x in a["runs"] if x["engine"] == "similarity"]
    assert sim and sim[0]["result_summary"]["filtered_similarity"] == rep["filtered_similarity"]
    assert sim[0]["result_summary"]["semantic_candidate_count"] is None
    assert "ai" not in {k.split("_")[0] for k in sim[0]["result_summary"]}


def test_unrelated_document_has_no_matches_and_zero_is_a_measured_value(setup, tmp_path):
    t = setup["teacher"]
    doc = submit(t, tmp_path, C.FILLER_EN)
    r = run(t, doc["id"])
    assert r["status"] == "COMPLETED"
    assert matches(t, r["id"]) == []
    # 0.0 here is a measured result over indexed sources (coverage recorded), not a placeholder
    assert r["report"]["filtered_similarity"] == 0.0
    assert r["coverage"]["repositories"][0]["indexed_sources"] == len(setup["srcs"])
    assert "statement" in r["coverage"]


def test_two_overlapping_sources_union_and_alternates(setup, tmp_path):
    """Passage A from 'gardens' and passage B from 'chess' inserted next to each other, plus a
    second source containing the same 'gardens' passage: union counts each word once and the
    other source is preserved as an alternate."""
    admin, t = setup["admin"], setup["teacher"]
    dup_source_text = C.FILLER_EL + " " + " ".join(C.EN["gardens"].split()[0:40])
    alt = add_src(admin, setup["repo"]["id"], tmp_path, "alt", dup_source_text, title="Alternate")
    text, span_a, na = C.insert_passage(C.FILLER_EN, C.EN["gardens"], 0, 40, 10)
    text2, span_b, nb = C.insert_passage(text, C.EN["chess"], 5, 20, 10 + 40 + 5)
    doc = submit(t, tmp_path, text2)
    r = run(t, doc["id"])
    rep = r["report"]
    assert rep["union_matched_word_count"] == na + nb == 60
    garden_cluster = [c for c in rep["clusters"] if c["primary"]["source_id"] in
                      (setup["srcs"]["gardens"]["id"], alt["id"])][0]
    ids = {garden_cluster["primary"]["source_id"]} | {a["source_id"] for a in garden_cluster["alternates"]}
    assert ids == {setup["srcs"]["gardens"]["id"], alt["id"]}
    # excluding the primary source keeps the alternate's evidence (numerator unchanged)
    rev = t.post(f"/api/v1/similarity/runs/{r['id']}/revisions",
                 json={"filters": {"excluded_source_ids": [garden_cluster["primary"]["source_id"]]}}).json()
    assert rev["result"]["union_matched_word_count"] == 60
    both = t.post(f"/api/v1/similarity/runs/{r['id']}/revisions",
                  json={"filters": {"excluded_source_ids": list(ids)}}).json()
    assert both["result"]["union_matched_word_count"] == nb


def test_greek_accent_and_case_variation_is_matched(setup, tmp_path):
    t = setup["teacher"]
    text, span, n = C.insert_passage(C.FILLER_EL, C.EL["elies"], 3, 25, 15, transform=C.strip_accents_lower)
    doc = submit(t, tmp_path, text)
    r = run(t, doc["id"])
    ms = [m for m in matches(t, r["id"]) if m["source_id"] == setup["srcs"]["elies"]["id"]]
    assert ms and ms[0]["kind"] == "exact"
    assert tuple(ms[0]["document_offsets"]) == span
    assert r["report"]["union_matched_word_count"] == n


def test_substitutions_are_found_by_approximate_alignment_only_identical_words_count(setup, tmp_path):
    t = setup["teacher"]
    # every 9th word replaced: identical runs of 8 words (the winnowing guarantee) make the source a
    # candidate; Smith-Waterman then aligns the whole passage across the substitutions
    text, span, n = C.insert_passage(C.FILLER_EN, C.EN["volcanoes"], 0, 54, 12,
                                     transform=C.substitute_every(9, "zebra"))
    doc = submit(t, tmp_path, text)
    r = run(t, doc["id"])
    ms = [m for m in matches(t, r["id"]) if m["source_id"] == setup["srcs"]["volcanoes"]["id"]]
    approx = [m for m in ms if m["kind"] == "approximate"]
    assert approx, ms
    a = approx[0]
    assert a["alignment"]["substituted"]  # substituted positions are recorded
    identical = n - n // 9
    assert a["matched_words"] > 8 + 1  # spans more than one exact run
    assert r["report"]["approximate_matched_word_count"] <= identical
    assert r["report"]["union_matched_word_count"] <= identical
    assert r["report"]["union_matched_word_count"] >= identical - 8  # alignment ends may trim a few words
    # approximate evidence can be excluded separately
    rev = t.post(f"/api/v1/similarity/runs/{r['id']}/revisions",
                 json={"filters": {"include_approximate": False}}).json()
    assert rev["result"]["approximate_matched_word_count"] == 0


def test_short_matches_stay_in_raw_evidence_but_not_in_filtered_score(setup, tmp_path):
    """A 6-word verified match (below the 8-word report filter) from a source that is a candidate
    because of a longer passage elsewhere. Matches shorter than the winnowing guarantee (8 words)
    are only found when the source is retrieved as a candidate; see docs/FINGERPRINTING.md."""
    t = setup["teacher"]
    text, _, n_long = C.insert_passage(C.FILLER_EN, C.EN["sleep"], 40, 20, 5)
    text, span, n = C.insert_passage(text, C.EN["sleep"], 10, 6, 5 + 20 + 30)  # 6 words < 8
    doc = submit(t, tmp_path, text)
    r = run(t, doc["id"])
    raw = sorted(m["matched_words"] for m in matches(t, r["id"]) if m["source_id"] == setup["srcs"]["sleep"]["id"]
                  and m["kind"] == "exact")
    assert raw == [6, 20]
    assert r["report"]["raw_matched_word_count"] == 26
    assert r["report"]["union_matched_word_count"] == 20
    rev = t.post(f"/api/v1/similarity/runs/{r['id']}/revisions", json={"filters": {"min_match_words": 5}}).json()
    assert rev["result"]["union_matched_word_count"] == 26


def test_quoted_and_cited_passage_groups_and_exclusions(setup, tmp_path):
    admin, t = setup["admin"], setup["teacher"]
    sid = setup["srcs"]["printing"]["id"]
    up = admin.patch(f"/api/v1/sources/{sid}", json={"author": "Papadopoulou, M.", "publication_date": "2019"})
    assert up.status_code == 200 and up.json()["metadata_provenance"]["author"] == "user_supplied"
    passage = " ".join(C.EN["printing"].split()[0:20])
    body = (C.FILLER_EN + " As Papadopoulou (2019) observed, “" + passage + "” and this remains true.\n\n" +
            " ".join(C.EN["chess"].split()[0:15]) + " is how the second section begins.")
    doc = submit(t, tmp_path, body)
    r = run(t, doc["id"])
    ms = matches(t, r["id"])
    quoted = [m for m in ms if m["quote_status"] == "quoted"]
    assert quoted and quoted[0]["citation_status"] == "cited_nearby"
    assert quoted[0]["citation_association"] == "consistent"  # author and year agree with source metadata
    assert quoted[0]["match_group"] in (3, 4)
    unquoted = [m for m in ms if m["source_id"] == setup["srcs"]["chess"]["id"]]
    assert unquoted and unquoted[0]["match_group"] == 1  # neither quoted nor cited
    before = r["report"]["union_matched_word_count"]
    rev = t.post(f"/api/v1/similarity/runs/{r['id']}/revisions",
                 json={"filters": {"exclude_quoted": True}}).json()
    assert rev["result"]["union_matched_word_count"] == before - 20
    assert rev["result"]["eligible_word_count"] == r["report"]["eligible_word_count"]  # numerator-only filter
    # raw evidence is unchanged by any revision; revision 1 is still available
    assert len(matches(t, r["id"])) == len(ms)
    revs = t.get(f"/api/v1/similarity/runs/{r['id']}/revisions").json()
    assert [x["revision"] for x in revs] == [1, 2]
    assert revs[0]["result"]["union_matched_word_count"] == before


def test_bibliography_exclusion_changes_numerator_and_denominator(setup, tmp_path):
    admin, t = setup["admin"], setup["teacher"]
    ref = "Rivers and channels. Journal of Lowland Studies, volume seven, pages one to nine."
    add_src(admin, setup["repo"]["id"], tmp_path, "bibsrc", C.FILLER_EL + " " + ref + " " + C.EL["kairos"])
    body = C.FILLER_EN + "\n\nReferences\n\n" + ref + "\n"
    doc = submit(t, tmp_path, body)
    r = run(t, doc["id"])
    rep = r["report"]
    assert rep["union_matched_word_count"] >= 8
    rev = t.post(f"/api/v1/similarity/runs/{r['id']}/revisions",
                 json={"filters": {"exclude_bibliography": True}}).json()["result"]
    assert rev["eligible_word_count"] < rep["eligible_word_count"]  # denominator shrinks
    assert rev["union_matched_word_count"] == 0  # numerator loses the bibliography match
    assert 0.0 <= rev["filtered_similarity"] <= 100.0


def test_invalid_filters_are_rejected(setup, tmp_path):
    t = setup["teacher"]
    doc = submit(t, tmp_path, C.FILLER_EN)
    r = run(t, doc["id"])
    bad = t.post(f"/api/v1/similarity/runs/{r['id']}/revisions", json={"filters": {"min_source_percent": 300}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_FILTERS"


def test_unprocessed_document_cannot_be_analysed(setup, tmp_path, monkeypatch):
    from ag_core.config import get_settings

    monkeypatch.setattr(get_settings(), "job_dispatch", "none")
    t = setup["teacher"]
    doc = submit(t, tmp_path, C.FILLER_EN)
    r = t.post(f"/api/v1/documents/{doc['id']}/similarity", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "DOCUMENT_NOT_PROCESSED"


# ----------------------------------------------------------------------------- comparisons


def _class(api, n_students=2):
    c = api.post("/api/v1/classrooms", json={"name": "Τμήμα Γ1"}).json()
    a = api.post(f"/api/v1/classrooms/{c['id']}/assignments", json={"title": "Εργασία"}).json()
    st = api.post(f"/api/v1/classrooms/{c['id']}/students", json={"count": n_students}).json()
    return c, a, st


def test_submission_to_submission_and_previous_draft_labelling(setup, tmp_path):
    t = setup["teacher"]
    c, a, st = _class(t)
    shared = " ".join(C.EN["sleep"].split())
    d1 = submit(t, tmp_path, C.FILLER_EN + " " + shared, assignment_id=a["id"], student_id=st[0]["id"])
    d2 = submit(t, tmp_path, shared + " " + C.FILLER_EL, assignment_id=a["id"], student_id=st[1]["id"])
    d1b = submit(t, tmp_path, C.FILLER_EN + " " + shared + " Final remarks follow.", assignment_id=a["id"],
                 student_id=st[0]["id"])  # second attempt by student 0
    r = run(t, d1b["id"], search_repositories=False, compare_assignment_submissions=True)
    assert r["mode"] == "documents"
    roles = {d["document_id"]: d["role"] for d in r["scope"]["documents"]}
    assert roles == {d1["id"]: "previous_draft", d2["id"]: "submission"}
    ms = matches(t, r["id"], include_passages="true")
    assert {m["source_role"] for m in ms} == {"previous_draft", "submission"}
    assert all(m["source_passage_redacted"] is False for m in ms)  # the teacher can access both documents
    rev = t.post(f"/api/v1/similarity/runs/{r['id']}/revisions",
                 json={"filters": {"exclude_previous_drafts": True}}).json()
    assert rev["result"]["union_matched_word_count"] == len(shared.split())  # still matched by student 1
    # excluding previous drafts from the comparison set altogether
    r2 = run(t, d1b["id"], search_repositories=False, compare_assignment_submissions=True,
             include_previous_drafts=False)
    assert {d["document_id"] for d in r2["scope"]["documents"]} == {d2["id"]}
    # a document is never compared with itself
    r3 = run(t, d2["id"], search_repositories=False, compare_document_ids=[d2["id"]], expect=422)
    assert r3["error"]["code"] == "NO_COMPARISON_TARGETS"


def test_batch_run_for_assignment(setup, tmp_path):
    t = setup["teacher"]
    c, a, st = _class(t, 3)
    texts = [C.FILLER_EN + " " + C.EN["rivers"], C.EN["rivers"] + " " + C.FILLER_EL, C.EL["vyzantio"]]
    for i, txt in enumerate(texts):
        submit(t, tmp_path, txt, assignment_id=a["id"], student_id=st[i]["id"])
    r = t.post(f"/api/v1/assignments/{a['id']}/similarity/batch", json={})
    assert r.status_code == 202, r.text
    runs = r.json()["items"]
    assert len(runs) == 3 and all(x["status"] == "COMPLETED" for x in runs)
    sims = sorted(x["report"]["filtered_similarity"] for x in runs)
    assert sims[-1] > 0


def test_assignment_filters_are_applied_to_new_runs(setup, tmp_path):
    t = setup["teacher"]
    c, a, st = _class(t, 1)
    r = t.put(f"/api/v1/assignments/{a['id']}/similarity/filters", json={"filters": {"min_match_words": 12,
                                                                                       "exclude_quoted": True}})
    assert r.status_code == 200 and r.json()["min_match_words"] == 12
    d = submit(t, tmp_path, C.FILLER_EN, assignment_id=a["id"], student_id=st[0]["id"])
    run_ = run(t, d["id"])
    assert run_["scope"]["filters"]["min_match_words"] == 12
    other = setup["make"]("teacher.a2@example.test")
    assert other.get(f"/api/v1/assignments/{a['id']}/similarity/filters").status_code == 404


# ----------------------------------------------------------------------------- authorization


def test_no_cross_institution_leakage_and_idor(setup, tmp_path):
    t_a, admin_a = setup["teacher"], setup["admin"]
    t_b = setup["make"]("teacher.b@example.test")
    # institution B indexes the same text in its own owner-scoped repository
    repo_b = mk_repo(t_b, name="B private", repository_type="teacher_reference", scope="owner")
    src_b = add_src(t_b, repo_b["id"], tmp_path, "b-rivers", C.EN["rivers"] + " " + C.FILLER_EL)
    text, span, n = C.insert_passage(C.FILLER_EN, C.EN["rivers"], 0, 30, 5)
    doc = submit(t_a, tmp_path, text)
    r = run(t_a, doc["id"])
    assert repo_b["id"] not in r["scope"]["repository_ids"]
    assert all(m["source_id"] != src_b["id"] for m in matches(t_a, r["id"]))
    # explicit repository selection outside the caller's scope -> 404
    bad = t_a.post(f"/api/v1/documents/{doc['id']}/similarity", json={"repository_ids": [repo_b["id"]]})
    assert bad.status_code == 404
    m_id = matches(t_a, r["id"])[0]["id"]
    for url in (f"/api/v1/similarity/runs/{r['id']}", f"/api/v1/similarity/runs/{r['id']}/matches",
                f"/api/v1/similarity/runs/{r['id']}/matches/{m_id}", f"/api/v1/similarity/runs/{r['id']}/revisions",
                f"/api/v1/repositories/{setup['repo']['id']}", f"/api/v1/repositories/{setup['repo']['id']}/sources",
                f"/api/v1/repositories/{setup['repo']['id']}/stats",
                f"/api/v1/sources/{setup['srcs']['rivers']['id']}",
                f"/api/v1/sources/{setup['srcs']['rivers']['id']}/text",
                f"/api/v1/documents/{doc['id']}/similarity", f"/api/v1/documents/{doc['id']}/citations",
                f"/api/v1/documents/{doc['id']}/integrity"):
        assert t_b.get(url).status_code == 404, url
    assert t_b.post(f"/api/v1/similarity/runs/{r['id']}/revisions", json={"filters": {}}).status_code == 404
    assert t_b.post(f"/api/v1/documents/{doc['id']}/similarity", json={}).status_code == 404
    assert t_b.delete(f"/api/v1/sources/{setup['srcs']['rivers']['id']}").status_code == 404
    assert t_b.delete(f"/api/v1/repositories/{setup['repo']['id']}").status_code == 404
    assert t_b.patch(f"/api/v1/repositories/{setup['repo']['id']}", json={"name": "x"}).status_code == 404
    assert t_b.post(f"/api/v1/repositories/{setup['repo']['id']}/reindex").status_code == 404
    # B cannot compare A's document either
    t_b_doc = submit(t_b, tmp_path, C.FILLER_EL)
    assert t_b.post(f"/api/v1/documents/{t_b_doc['id']}/similarity",
                    json={"search_repositories": False, "compare_document_ids": [doc["id"]]}).status_code == 404
    # random ids
    for url in (f"/api/v1/similarity/runs/{uuid.uuid4()}", f"/api/v1/sources/{uuid.uuid4()}",
                f"/api/v1/repositories/{uuid.uuid4()}"):
        assert t_a.get(url).status_code == 404
    # search never returns another institution's sources
    res = t_b.get("/api/v1/search/sources?q=lowland%20forests").json()
    assert {i["source_id"] for i in res["items"]} == {src_b["id"]}
    res_a = t_a.get("/api/v1/search/sources?q=lowland%20forests").json()
    assert src_b["id"] not in {i["source_id"] for i in res_a["items"]}
    del admin_a


def test_owner_scope_grants_and_passage_redaction(setup, tmp_path, world):
    t1 = setup["teacher"]
    t2 = setup["make"]("teacher.a2@example.test")
    own = mk_repo(t1, name="Mine", repository_type="teacher_reference", scope="owner")
    src = add_src(t1, own["id"], tmp_path, "mine", C.EL["nautilia"] + " " + C.FILLER_EN)
    assert t2.get(f"/api/v1/repositories/{own['id']}").status_code == 404
    # members cannot create institution-wide repositories
    r = t2.post("/api/v1/repositories", json={"name": "x", "repository_type": "institution_owned",
                                              "scope": "institution"})
    assert r.status_code == 403
    text, span, n = C.insert_passage(C.FILLER_EL, C.EL["nautilia"], 0, 30, 10)
    d2 = submit(t2, tmp_path, text)
    r0 = run(t2, d2["id"])
    assert own["id"] not in r0["scope"]["repository_ids"]
    # a 'match' grant lets teacher 2 match against it, but not see the source text
    g = t1.post(f"/api/v1/repositories/{own['id']}/permissions",
                json={"permission": "match", "user_id": str(world.teacher_a2.id)})
    assert g.status_code == 201, g.text
    t1.patch(f"/api/v1/repositories/{own['id']}", json={"passage_visibility": "match_only"})
    r1 = run(t2, d2["id"])
    ms = [m for m in matches(t2, r1["id"], include_passages="true") if m["source_id"] == src["id"]]
    assert ms and ms[0]["source_passage"] is None and ms[0]["source_passage_redacted"] is True
    assert ms[0]["document_passage"] == text[span[0]:span[1]]
    assert t2.get(f"/api/v1/sources/{src['id']}/text").status_code == 404
    # a grantee can neither manage the repository nor list its grants
    assert t2.get(f"/api/v1/repositories/{own['id']}/permissions").status_code == 403
    assert t2.delete(f"/api/v1/sources/{src['id']}").status_code == 403
    # revoking the grant removes access again
    perm_id = g.json()["id"]
    assert t1.delete(f"/api/v1/repositories/{own['id']}/permissions/{perm_id}").status_code == 204
    assert t2.get(f"/api/v1/repositories/{own['id']}").status_code == 404


def test_submissions_are_indexed_only_explicitly_with_an_authorization_basis(setup, tmp_path, db):
    from ag_core.models import Source

    admin, t = setup["admin"], setup["teacher"]
    c, a, st = _class(t, 2)
    d1 = submit(t, tmp_path, C.EN["chess"] + " " + C.FILLER_EN, assignment_id=a["id"], student_id=st[0]["id"])
    assert db.scalar(select(func.count()).select_from(Source).where(Source.origin_document_id == uuid.UUID(d1["id"]))
                     ) == 0  # nothing indexed automatically
    prev = mk_repo(admin, name="Previous", repository_type="previous_submissions")
    assert prev["passage_visibility"] == "match_only"
    no_basis = admin.post(f"/api/v1/repositories/{prev['id']}/index-submissions", json={"document_ids": [d1["id"]],
                                                                                          "authorization_basis": ""})
    assert no_basis.status_code == 422
    ok = admin.post(f"/api/v1/repositories/{prev['id']}/index-submissions",
                    json={"document_ids": [d1["id"]], "authorization_basis": "Policy 4.2, approved by senate"})
    assert ok.status_code == 202, ok.text
    # wrong repository type
    wrong = admin.post(f"/api/v1/repositories/{setup['repo']['id']}/index-submissions",
                       json={"document_ids": [d1["id"]], "authorization_basis": "Policy 4.2"})
    assert wrong.status_code == 422 and wrong.json()["error"]["code"] == "REPOSITORY_TYPE_MISMATCH"
    d2 = submit(t, tmp_path, C.FILLER_EL + " " + C.EN["chess"], assignment_id=a["id"], student_id=st[1]["id"])
    r = run(t, d2["id"], repository_ids=[prev["id"]])
    ms = matches(t, r["id"], include_passages="true")
    assert ms and all(m["source_kind"] == "submission" and m["source_passage_redacted"] for m in ms)
    # the indexed submission's own run never matches its own source record
    r_self = run(t, d1["id"], repository_ids=[prev["id"]])
    assert matches(t, r_self["id"]) == []


# ----------------------------------------------------------------------------- deletion propagation


def test_deleting_a_source_removes_derived_data_and_marks_runs_stale(setup, tmp_path, db):
    from ag_core.models import (
        Document,
        DocumentVersion,
        SimilarityMatch,
        SourceFingerprint,
        SourceLshBand,
        SourceMinhash,
        SourceVersion,
    )

    admin, t = setup["admin"], setup["teacher"]
    sid = setup["srcs"]["rivers"]["id"]
    origin = uuid.UUID(setup["srcs"]["rivers"]["origin_document_id"])
    sv_id = db.execute(select(SourceVersion.id).where(SourceVersion.source_id == uuid.UUID(sid))).scalar_one()
    text, span, n = C.insert_passage(C.FILLER_EN, C.EN["rivers"], 0, 30, 5)
    doc = submit(t, tmp_path, text)
    r = run(t, doc["id"])
    assert matches(t, r["id"])
    assert admin.delete(f"/api/v1/sources/{sid}").status_code == 204
    db.expire_all()
    for model in (SourceFingerprint, SourceLshBand, SourceMinhash):
        assert db.scalar(select(func.count()).select_from(model).where(model.source_version_id == sv_id)) == 0
    assert db.get(Document, origin) is None
    assert db.scalar(select(func.count()).select_from(DocumentVersion).where(
        DocumentVersion.document_id == origin)) == 0
    assert db.scalar(select(func.count()).select_from(SimilarityMatch).where(
        SimilarityMatch.source_id == uuid.UUID(sid))) == 0
    after = t.get(f"/api/v1/similarity/runs/{r['id']}").json()
    assert after["stale"] is True and after["stale_reason"] == "source_deleted"
    # a new run no longer finds the deleted source; search no longer returns it
    r2 = run(t, doc["id"])
    assert matches(t, r2["id"]) == []
    res = t.get("/api/v1/search/sources?q=lowland%20forests").json()
    assert sid not in {i["source_id"] for i in res["items"]}
    assert admin.get(f"/api/v1/repositories/{setup['repo']['id']}").json()["source_count"] == len(setup["srcs"]) - 1


def test_deleting_a_compared_document_or_indexed_submission_propagates(setup, tmp_path, db):
    from ag_core.models import Source

    admin, t = setup["admin"], setup["teacher"]
    c, a, st = _class(t, 2)
    d1 = submit(t, tmp_path, C.EN["printing"] + " " + C.FILLER_EN, assignment_id=a["id"], student_id=st[0]["id"])
    d2 = submit(t, tmp_path, C.FILLER_EL + " " + C.EN["printing"], assignment_id=a["id"], student_id=st[1]["id"])
    prev = mk_repo(admin, name="Previous", repository_type="previous_submissions")
    admin.post(f"/api/v1/repositories/{prev['id']}/index-submissions",
               json={"document_ids": [d1["id"]], "authorization_basis": "Policy 4.2"})
    r = run(t, d2["id"], repository_ids=[prev["id"]], compare_document_ids=[d1["id"]])
    assert {m["source_role"] for m in matches(t, r["id"])} >= {"submission"}
    assert t.delete(f"/api/v1/documents/{d1['id']}").status_code == 204
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Source).where(Source.origin_document_id == uuid.UUID(d1["id"]))
                     ) == 0
    after = t.get(f"/api/v1/similarity/runs/{r['id']}").json()
    assert after["stale"] is True
    assert matches(t, r["id"]) == []
    assert admin.get(f"/api/v1/repositories/{prev['id']}").json()["source_count"] == 0


def test_deleting_a_repository_cascades(setup, tmp_path, db):
    from ag_core.models import Source, SourceFingerprint

    admin = setup["admin"]
    assert admin.delete(f"/api/v1/repositories/{setup['repo']['id']}").status_code == 204
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Source)) == 0
    assert db.scalar(select(func.count()).select_from(SourceFingerprint)) == 0


# ----------------------------------------------------------------------------- search


def test_full_text_search_keyword_phrase_greek_and_pagination(setup):
    t = setup["teacher"]
    r = t.get("/api/v1/search/sources?q=molten%20rock").json()
    assert r["items"][0]["source_id"] == setup["srcs"]["volcanoes"]["id"]
    assert r["ranking"] == "ts_rank_cd"
    assert r["items"][0]["snippet"] and "[[" in r["items"][0]["snippet"]
    ph = t.get("/api/v1/search/sources?q=quiet%20pools&mode=phrase").json()
    assert [i["source_id"] for i in ph["items"]] == [setup["srcs"]["rivers"]["id"]]
    no = t.get("/api/v1/search/sources?q=pools%20quiet&mode=phrase").json()
    assert no["total"] == 0
    gr = t.get("/api/v1/search/sources?q=ελαιοτριβείο").json()  # Greek stemming/accent handling by PostgreSQL
    assert setup["srcs"]["elies"]["id"] in {i["source_id"] for i in gr["items"]}
    page = t.get("/api/v1/search/sources?q=the&limit=1&offset=0").json()
    assert page["limit"] == 1 and len(page["items"]) <= 1
    assert t.get("/api/v1/search/sources?q=x&mode=fuzzy").status_code == 422


# ----------------------------------------------------------------------------- providers & URL


def test_url_ingestion_disabled_and_providers_disabled_by_default(setup):
    admin, rid = setup["admin"], setup["repo"]["id"]
    r = admin.post(f"/api/v1/repositories/{rid}/sources/url", json={"url": "https://example.org/page"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "URL_INGESTION_DISABLED"
    r = admin.post(f"/api/v1/repositories/{rid}/imports", json={"provider": "openalex", "query": "rivers"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "ACADEMIC_PROVIDER_DISABLED"
    cov = admin.get("/api/v1/similarity/coverage").json()
    codes = {p["provider"]: p["code"] for p in cov["providers"]}
    assert codes["internet_search"] == "INTERNET_SEARCH_NOT_CONFIGURED"
    assert codes["openalex"] == "ACADEMIC_PROVIDER_DISABLED"
    assert codes["semantic"] == "SEMANTIC_MODEL_UNAVAILABLE"


def test_metadata_only_imports_are_never_matched_and_provider_failures_are_reported(setup, db):
    """Provider objects are TEST DOUBLES returning records parsed from recorded real responses."""
    import json
    from pathlib import Path

    from ag_core.authz import load_principal
    from ag_core.errors import AppError
    from ag_core.models import User
    from ag_core.services import repositories as svc
    from ag_similarity.providers import ProviderError, parse_openalex

    fixture = Path(__file__).parents[1] / "fixtures" / "providers" / "openalex_works_search_2026-12-09.json"
    payload = json.loads(fixture.read_text())

    class Recorded:
        name = "openalex"

        def search(self, query, *, limit=10):
            return parse_openalex(payload)[:limit]

    class Failing:
        name = "openalex"

        def search(self, query, *, limit=10):
            raise ProviderError("PROVIDER_TIMEOUT", "provider timed out")

    user = db.execute(select(User).where(User.email == "admin.a@example.test")).scalar_one()
    p = load_principal(db, user)
    rid = uuid.UUID(setup["repo"]["id"])
    out = svc.import_from_provider(db, p, rid, provider="openalex", query="q", limit=3, provider_obj=Recorded())
    db.commit()
    assert out["created"]
    for sid in out["created"]:
        s = setup["admin"].get(f"/api/v1/sources/{sid}").json()
        assert s["fulltext_available"] is False
        assert s["latest_version"]["indexing_status"] == "metadata_only"
        assert s["metadata_provenance"]["title"] == "openalex"
    with pytest.raises(AppError) as exc:
        svc.import_from_provider(db, p, rid, provider="openalex", query="q", provider_obj=Failing())
    assert exc.value.code == "PROVIDER_TIMEOUT" and exc.value.status_code == 502
    db.rollback()
    # metadata-only sources are not searchable as full text and never become candidates
    t = setup["teacher"]
    title = setup["admin"].get(f"/api/v1/sources/{out['created'][0]}").json()["title"]
    r = t.get("/api/v1/search/sources", params={"q": title[:60]}).json()
    assert not set(out["created"]) & {i["source_id"] for i in r["items"]}


# ----------------------------------------------------------------------------- citations & integrity


def test_citations_endpoint_and_integrity_flags(setup, tmp_path, fx):
    t = setup["teacher"]
    doc = submit(t, tmp_path, "Όπως σημειώνει ο Παπαδόπουλος (2020, σ. 15), «η θάλασσα ενώνει». "
                              "Smith et al. (2019) disagree [3]. See doi:10.1234/abcd.5678 for details.")
    c = t.get(f"/api/v1/documents/{doc['id']}/citations").json()
    kinds = {x["kind"] for x in c["citations"]}
    assert {"author_date", "numeric", "doi"} <= kinds or {"narrative", "numeric", "doi"} <= kinds
    assert any(q["kind"] == "guillemet" for q in c["quotations"])
    r = t.upload(fx("formatting.docx"), mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert r.status_code == 201, r.text
    insp = t.post(f"/api/v1/documents/{r.json()['id']}/integrity")
    assert insp.status_code == 201, insp.text
    codes = {f["code"] for f in insp.json()["flags"]}
    assert "HIDDEN_TEXT" in codes and "WHITE_TEXT" in codes
    assert all(f["legitimate_explanations"] for f in insp.json()["flags"])
    assert "misconduct" in insp.json()["interpretation"]
    got = t.get(f"/api/v1/documents/{r.json()['id']}/integrity").json()
    assert got["id"] == insp.json()["id"]
    a = t.get(f"/api/v1/documents/{r.json()['id']}/analyses").json()
    integ = [x for x in a["runs"] if x["engine"] == "integrity"][0]
    assert integ["result_summary"]["flag_count"] == len(insp.json()["flags"])
    assert "similarity" not in integ["result_summary"]


def test_source_search_without_accessible_repositories_returns_empty_result(world, make_client):
    # regression (found by the Phase 4 E2E suite): the empty result lacked ``mode`` and failed with 500
    t = make_client("teacher.b@example.test")
    r = t.get("/api/v1/search/sources", params={"q": "harbour", "mode": "keyword"})
    assert r.status_code == 200, r.text
    assert r.json()["items"] == [] and r.json()["mode"] == "keyword"
