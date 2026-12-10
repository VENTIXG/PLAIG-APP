"""Phase 2 similarity benchmark.

Runs the REAL stack (FastAPI app, PostgreSQL, sandboxed extraction, indexing and similarity
jobs) against a dedicated, freshly migrated benchmark database and measures:

* exact-match precision / recall and boundary error per constructed case,
* score correctness (reported union words vs. the number of words inserted by construction),
* source attribution (primary source == the source the passage was taken from),
* candidate-retrieval recall (fingerprint index + LSH) and MinHash/LSH detection rate vs. theory,
* approximate-alignment precision,
* indexing, similarity-run and search latency, peak Python memory of a run, index size,
* authorization correctness (no evidence from another institution's repository).

GROUND TRUTH is defined by construction (tests/fixtures/similarity_corpus.py): we know which
words were inserted where. Detector output is never used as ground truth.

Usage (needs PostgreSQL; the database is DROPPED and recreated):

    .venv/bin/python benchmarks/similarity/run_benchmark.py \
        --database-url postgresql+psycopg://USER:PASS@localhost:5432/academicguard_bench \
        --distractors 200 --out docs/test-results/phase2-benchmark.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import secrets
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _env(database_url: str) -> None:
    os.environ.update({
        "AG_ENVIRONMENT": "test", "AG_DATABASE_URL": database_url, "AG_STORAGE_ROOT": tempfile.mkdtemp(),
        "AG_SECRET_KEY": secrets.token_urlsafe(32), "AG_COOKIE_SECURE": "false", "AG_JOB_DISPATCH": "inline",
        "AG_ARGON2_TIME_COST": "1", "AG_ARGON2_MEMORY_KIB": "8192", "AG_ARGON2_PARALLELISM": "1",
        "AG_LOG_LEVEL": "WARNING", "AG_REDIS_URL": "redis://localhost:6379/14",
    })


def _migrate(database_url: str) -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    eng = create_engine(database_url)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    eng.dispose()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


# ----------------------------------------------------------------------------- metrics helpers
#
# In every fixture, similarity token i is whitespace word i (the texts contain no hyphens,
# apostrophes or digits; the run's document_word_count is checked against len(text.split())).
# Ground truth is therefore a set of WORD INDICES fixed by construction.

PUNCT = ".,;:!?«»“”\"'()[]·;"


def stripped_char_span(text: str, w_start: int, w_end: int) -> tuple[int, int]:
    """Character span of whitespace words [w_start, w_end) without leading/trailing punctuation."""
    ws = text.split(" ")
    a = sum(len(w) + 1 for w in ws[:w_start])
    b = a + len(" ".join(ws[w_start:w_end]))
    while a < b and text[a] in PUNCT:
        a += 1
    while b > a and text[b - 1] in PUNCT:
        b -= 1
    return a, b


def boundary_error(truth: tuple[int, int], detected: list[tuple[int, int]]) -> int | None:
    """|start error| + |end error| in words, against the detected interval overlapping most."""
    best, best_ov = None, 0
    for d in detected:
        ov = min(truth[1], d[1]) - max(truth[0], d[0])
        if ov > best_ov:
            best, best_ov = d, ov
    if best is None:
        return None
    return abs(best[0] - truth[0]) + abs(best[1] - truth[1])


# ----------------------------------------------------------------------------- the benchmark


def _t(source: str, a: int, b: int, exclude: set[int] | None = None) -> dict:
    exclude = set(exclude or ())
    while a < b and a in exclude:  # a substituted word at either end is not part of the copied passage
        a += 1
    while b > a and (b - 1) in exclude:
        b -= 1
    return {"source": source, "words": (a, b), "exclude": sorted(x for x in exclude if a <= x < b)}


def build_cases(C):
    """Each case: name, text, truth (list of word ranges per source, minus excluded positions)."""
    cases = []

    def ins(name, filler, src_key, src_text, start, n, at, transform=None, note="", exclude_every=None):
        text, _span, k = C.insert_passage(filler, src_text, start, n, at, transform)
        exc = {at + i for i in range(k) if exclude_every and (i + 1) % exclude_every == 0}
        cases.append({"name": name, "text": text, "truth": [_t(src_key, at, at + k, exc)], "note": note})

    for key, src in (("rivers", C.EN["rivers"]), ("vyzantio", C.EL["vyzantio"])):
        cases.append({"name": f"identical_{key}", "text": src, "truth": [_t(key, 0, len(src.split()))],
                      "note": "submission identical to a source"})
    cases.append({"name": "unrelated_en", "text": C.FILLER_EN, "truth": [], "note": "no shared passage"})
    cases.append({"name": "unrelated_el", "text": C.FILLER_EL, "truth": [], "note": "no shared passage"})
    for n in (8, 12, 20, 40):
        ins(f"partial_copy_{n}w", C.FILLER_EN, "printing", C.EN["printing"], 5, n, 30, note=f"{n} copied words")
    ins("partial_copy_el_25w", C.FILLER_EL, "nautilia", C.EL["nautilia"], 0, 25, 20)
    ins("greek_accents_case", C.FILLER_EL, "elies", C.EL["elies"], 3, 30, 10, C.strip_accents_lower,
        note="accents removed and upper case")
    t1, _, k1 = C.insert_passage(C.FILLER_EN, C.EN["gardens"], 0, 30, 10)
    t2, _, k2 = C.insert_passage(t1, C.EN["chess"], 10, 25, 10 + k1)
    cases.append({"name": "two_sources_adjacent", "text": t2, "note": "two passages from different sources, adjacent",
                  "truth": [_t("gardens", 10, 10 + k1), _t("chess", 10 + k1, 10 + k1 + k2)]})
    ins("substitutions_every_9th", C.FILLER_EN, "volcanoes", C.EN["volcanoes"], 0, 54, 12,
        C.substitute_every(9, "zebra"), note="every 9th word substituted (identical runs of 8)", exclude_every=9)
    ins("substitutions_every_4th", C.FILLER_EN, "volcanoes", C.EN["volcanoes"], 0, 48, 12,
        C.substitute_every(4, "zebra"), note="every 4th word substituted (identical runs of 3 < k=5): "
        "KNOWN LIMIT, not retrievable by the fingerprint index", exclude_every=4)

    def drop_every(n):
        return lambda ws: [w for i, w in enumerate(ws) if (i + 1) % n]

    ins("deletions_every_10th", C.FILLER_EN, "sleep", C.EN["sleep"], 0, 60, 8, drop_every(10),
        note="every 10th source word deleted")
    reordered = C.shuffled_sentences(C.EN["chess"], 7)
    truth, i = [], 0
    for sent in reordered.split(". "):
        n = len(sent.split())
        truth.append(_t("chess", i, i + n))
        i += n
    cases.append({"name": "reordered_sentences", "text": reordered, "truth": truth, "note": "sentences shuffled"})
    passage = " ".join(C.EN["printing"].split()[0:20])
    prefix = C.FILLER_EN + " As Papadopoulou (2019) observed, “"
    quoted = prefix + passage + "” in her study."
    qa = len(prefix.split()) - 1  # the opening quote mark is attached to the first copied word
    cases.append({"name": "cited_quote", "text": quoted, "note": "quoted and cited; excluded by exclude_quoted",
                  "truth": [_t("printing", qa, qa + 20)]})
    ins("missing_quotes", C.FILLER_EN, "printing", C.EN["printing"], 0, 20, 30, note="copied without quotation")
    ins("mixed_language", C.FILLER_EL, "rivers", C.EN["rivers"], 20, 25, 30, note="English passage in Greek text")
    cases.append({"name": "translated_el_to_en", "text": C.FILLER_EN + " " + TRANSLATION_EN, "truth": [],
                  "translated_truth": "elies",
                  "note": "English translation of a Greek source: translated matching is UNAVAILABLE"})
    return cases


COMMON_PHRASE = "on the other hand, it is important to note that"


# A translation (written for this benchmark) of the first sentences of C.EL["elies"].
TRANSLATION_EN = ("Growing olives requires patience, because a young tree needs several years before it gives a "
                  "steady harvest. Producers prune the trees in winter so that light enters the interior of the "
                  "crown and diseases are reduced.")


def lsh_theory_check(trials: int = 400) -> list[dict]:
    """Detection rate of the LSH banding at controlled Jaccard similarities vs. 1-(1-J^r)^b."""
    from ag_similarity.minhash import MinHashConfig, band_keys, candidate_probability, signature

    cfg = MinHashConfig()
    rng = random.Random(1234)  # noqa: S311 - deterministic benchmark data
    out = []
    for j in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8):
        hits = 0
        for _ in range(trials):
            n = 200
            inter = round(2 * n * j / (1 + j))  # |A∩B| for |A|=|B|=n and Jaccard j
            base = [rng.getrandbits(61) for _ in range(inter)]
            a = set(base + [rng.getrandbits(61) for _ in range(n - inter)])
            b = set(base + [rng.getrandbits(61) for _ in range(n - inter)])
            ka, kb = band_keys(signature(a, cfg), cfg), band_keys(signature(b, cfg), cfg)
            hits += any(x == y for x, y in zip(ka, kb, strict=True))
        out.append({"jaccard": j, "trials": trials, "detected_rate": round(hits / trials, 3),
                    "theoretical": round(candidate_probability(j, cfg), 3)})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--distractors", type=int, default=200)
    ap.add_argument("--distractor-words", type=int, default=400)
    ap.add_argument("--out", default=str(ROOT / "docs" / "test-results" / "phase2-benchmark.json"))
    args = ap.parse_args()
    _env(args.database_url)
    _migrate(args.database_url)

    from ag_api.main import create_app
    from ag_core.db import SessionLocal
    from ag_core.models import RoleCode
    from ag_core.services import accounts
    from fastapi.testclient import TestClient
    from sqlalchemy import text as sql

    from tests.fixtures import similarity_corpus as C

    password = secrets.token_urlsafe(18)
    db = SessionLocal()
    ia = accounts.create_institution(db, "Bench A", "bench-a")
    ib = accounts.create_institution(db, "Bench B", "bench-b")
    for email, inst, role in (("admin@a.bench", ia.id, RoleCode.INSTITUTION_ADMIN),
                              ("teacher@a.bench", ia.id, RoleCode.TEACHER),
                              ("teacher@b.bench", ib.id, RoleCode.TEACHER)):
        u = accounts.create_user(db, email, email, password)
        accounts.add_membership(db, u, inst, role)
    db.commit()
    db.close()

    def client(email):
        c = TestClient(create_app())
        r = c.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
        return c

    admin, teacher, teacher_b = client("admin@a.bench"), client("teacher@a.bench"), client("teacher@b.bench")
    work = Path(tempfile.mkdtemp())

    def upload_source(api, rid, name, body, **meta):
        p = work / f"{name}.txt"
        p.write_text(body, encoding="utf-8")
        with open(p, "rb") as fh:
            r = api.post(f"/api/v1/repositories/{rid}/sources", files={"file": (p.name, fh, "text/plain")},
                         data=meta)
        assert r.status_code == 201, r.text
        return r.json()

    repo = admin.post("/api/v1/repositories", json={"name": "Bench refs", "repository_type": "institution_owned",
                                                    "scope": "institution"}).json()
    repo_b = teacher_b.post("/api/v1/repositories", json={"name": "B refs", "repository_type": "teacher_reference",
                                                          "scope": "owner"}).json()
    results: dict = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     "environment": {"python": platform.python_version(), "platform": platform.platform(),
                                     "cpu_count": os.cpu_count()},
                     "ground_truth": "by construction (tests/fixtures/similarity_corpus.py); not detector output"}

    # --- indexing: real sources + synthetic distractors (deterministic, labelled)
    t_index = []
    sources: dict[str, dict] = {}
    for key, body in list(C.EN.items()) + list(C.EL.items()):
        t0 = time.perf_counter()
        sources[key] = upload_source(admin, repo["id"], key, body, title=key, author="Papadopoulou, M."
                                     if key == "printing" else "Bench author", publication_date="2019")
        t_index.append(time.perf_counter() - t0)
    # institution B has its own copy of 'rivers' and 'sleep' (leakage check)
    b_src = [upload_source(teacher_b, repo_b["id"], f"b-{k}", C.EN[k] + " " + C.FILLER_EL)["id"]
             for k in ("rivers", "sleep")]
    vocab = sorted({w.strip(".,").lower() for t in list(C.EN.values()) + [C.FILLER_EN] for w in t.split()})
    rng = random.Random(42)  # noqa: S311 - deterministic synthetic distractors
    common_tail = " " + COMMON_PHRASE
    for i in range(args.distractors):
        body = " ".join(rng.choice(vocab) for _ in range(args.distractor_words)) + common_tail + "."
        t0 = time.perf_counter()
        upload_source(admin, repo["id"], f"distractor-{i}", body, title=f"Synthetic distractor {i}")
        t_index.append(time.perf_counter() - t0)

    db = SessionLocal()
    sizes = {t: db.execute(sql(f"SELECT pg_total_relation_size('{t}')")).scalar_one() for t in (  # noqa: S608
        "source_fingerprints", "source_lsh_bands", "source_minhash", "source_versions", "document_texts")}
    n_fp = db.execute(sql("SELECT count(*) FROM source_fingerprints")).scalar_one()
    n_tokens = db.execute(sql("SELECT coalesce(sum(token_count),0) FROM source_versions")).scalar_one()
    db.close()
    n_sources = len(sources) + args.distractors
    results["indexing"] = {
        "sources": n_sources, "source_tokens": int(n_tokens), "fingerprints": int(n_fp),
        "fingerprint_density": round(n_fp / max(1, n_tokens), 4), "expected_density_2_over_w_plus_1": 0.4,
        "seconds_per_source_upload_process_index": {"median": round(statistics.median(t_index), 4),
                                                    "p95": round(sorted(t_index)[int(0.95 * len(t_index)) - 1], 4)},
        "relation_bytes": sizes, "fingerprint_bytes_per_source": round(sizes["source_fingerprints"] / n_sources),
        "note": "times include upload, sandboxed extraction, processing and indexing (inline dispatch)"}

    # --- cases
    cases = build_cases(C)
    per_case = []
    run_times = []
    tot_tp = tot_fp = tot_fn = 0
    cand_hit = cand_total = 0
    approx_tp = approx_det = 0
    all_found_sources: set[str] = set()
    for case in cases:
        p = work / f"case-{case['name']}.txt"
        p.write_text(case["text"], encoding="utf-8")
        with open(p, "rb") as fh:
            d = teacher.post("/api/v1/documents/upload", files={"file": (p.name, fh, "text/plain")}).json()
        t0 = time.perf_counter()
        run = teacher.post(f"/api/v1/documents/{d['id']}/similarity", json={}).json()
        run_times.append(time.perf_counter() - t0)
        ms = teacher.get(f"/api/v1/similarity/runs/{run['id']}/matches?limit=500").json()["items"]
        raw = teacher.get(f"/api/v1/documents/{d['id']}/text").json()["text"]
        assert raw == case["text"], "layer-B text differs from the constructed text"
        assert run["document_word_count"] == len(raw.split()), "token/word correspondence assumption violated"
        truth_words: set[int] = set()
        for tr in case["truth"]:
            truth_words |= set(range(*tr["words"])) - set(tr["exclude"])
        rep = run["report"]
        counted = [m for m in ms if m["matched_words"] >= 8]  # evidence the default report counts
        det_exact: set[int] = set()
        det_approx: set[int] = set()
        for m in counted:
            if m["kind"] == "exact":
                det_exact |= set(range(*m["document_token_interval"]))
            else:
                det_approx |= set(m["alignment"]["matched_q"])  # identical aligned positions only
        det = det_exact | det_approx
        tp, fp_, fn = len(det & truth_words), len(det - truth_words), len(truth_words - det)
        tot_tp, tot_fp, tot_fn = tot_tp + tp, tot_fp + fp_, tot_fn + fn
        approx_det += len(det_approx)
        approx_tp += len(det_approx & truth_words)
        expected_sources = {sources[tr["source"]]["id"] for tr in case["truth"]}
        found_sources = {m["source_id"] for m in counted}
        cand_total += len(expected_sources)
        cand_hit += len(expected_sources & found_sources)
        intervals = [tuple(m["document_token_interval"]) for m in counted]
        boundary = [boundary_error(tuple(tr["words"]), intervals) for tr in case["truth"]]
        char_exact = None
        if case["truth"] and all(not tr["exclude"] for tr in case["truth"]):
            want = {stripped_char_span(raw, *tr["words"]) for tr in case["truth"]}
            got = {tuple(m["document_offsets"]) for m in counted}
            char_exact = want <= got
        primaries = {c["primary"]["source_id"] for c in rep["clusters"]}
        expected_words = len(truth_words)
        entry = {
            "case": case["name"], "note": case["note"], "document_words": run["document_word_count"],
            "truth_words": expected_words, "reported_union_words": rep["union_matched_word_count"],
            "reported_exact_words": rep["exact_matched_word_count"],
            "reported_approximate_words": rep["approximate_matched_word_count"],
            "filtered_similarity": rep["filtered_similarity"],
            "expected_similarity_by_construction": round(100 * expected_words / run["document_word_count"], 2)
            if run["document_word_count"] else None,
            "word_precision": round(tp / (tp + fp_), 4) if tp + fp_ else None,
            "word_recall": round(tp / (tp + fn), 4) if tp + fn else None,
            "boundary_error_words": boundary, "char_offsets_exact": char_exact,
            "expected_sources_found": expected_sources <= found_sources,
            "primary_sources_correct": (primaries <= expected_sources) if expected_sources else not primaries,
            "unexpected_sources_in_counted_evidence": len(found_sources - expected_sources),
            "run_seconds": round(run_times[-1], 4),
        }
        all_found_sources |= {m["source_id"] for m in ms}
        if case["name"] == "cited_quote":
            rev = teacher.post(f"/api/v1/similarity/runs/{run['id']}/revisions",
                               json={"filters": {"exclude_quoted": True}}).json()["result"]
            q = [m for m in ms if m["quote_status"] == "quoted"]
            entry["quote_detected"] = bool(q)
            entry["citation_status"] = q[0]["citation_status"] if q else None
            entry["citation_association"] = q[0]["citation_association"] if q else None
            entry["union_after_exclude_quoted"] = rev["union_matched_word_count"]
        if case["name"] == "missing_quotes":
            entry["match_groups"] = sorted({m["match_group"] for m in counted})
        if case.get("translated_truth"):
            entry["translated_stage"] = run["coverage"]["optional_stages"]["translated"]["code"]
        per_case.append(entry)

    # --- common (boilerplate) phrase shared by every distractor: a genuine verified overlap whose
    # reporting depends on the high-frequency threshold (hashes in > max_hash_df sources are skipped)
    p = work / "common.txt"
    p.write_text(C.FILLER_EN + " " + COMMON_PHRASE[0].upper() + COMMON_PHRASE[1:] + " results vary.", encoding="utf-8")
    with open(p, "rb") as fh:
        d = teacher.post("/api/v1/documents/upload", files={"file": (p.name, fh, "text/plain")}).json()
    rc = teacher.post(f"/api/v1/documents/{d['id']}/similarity", json={}).json()
    results["common_phrase"] = {
        "phrase_words": len(COMMON_PHRASE.split()), "sources_containing_phrase": args.distractors,
        "max_hash_df": rc["params"]["max_hash_df"],
        "high_frequency_hashes_skipped": rc["stats"]["candidates"]["high_frequency_skipped"]
        if rc.get("stats") else None,
        "reported_union_words": rc["report"]["union_matched_word_count"],
        "candidates_verified": rc["coverage"]["indexed_candidates_verified"],
        "interpretation": "verified textual overlap with boilerplate; not counted as a detector error",
    }

    # --- authorization: B's teacher checks with the same text as identical_en
    p = work / "b-case.txt"
    p.write_text(C.EN["rivers"], encoding="utf-8")
    with open(p, "rb") as fh:
        d = teacher_b.post("/api/v1/documents/upload", files={"file": (p.name, fh, "text/plain")}).json()
    rb = teacher_b.post(f"/api/v1/documents/{d['id']}/similarity", json={}).json()
    mb = teacher_b.get(f"/api/v1/similarity/runs/{rb['id']}/matches?limit=500").json()["items"]
    a_ids = {s["id"] for s in sources.values()}
    leaks_b = sum(1 for m in mb if m["source_id"] in a_ids)
    leaks_a = len(all_found_sources & set(b_src))  # A's runs (incl. identical 'rivers') vs B's copies
    results["authorization"] = {
        "b_run_matched_own_repository": bool(mb) and all(m["source_id"] in b_src for m in mb),
        "evidence_from_other_institution_in_b_run": leaks_b,
        "evidence_from_other_institution_in_a_runs": leaks_a,
        "a_cannot_read_b_run": teacher.get(f"/api/v1/similarity/runs/{rb['id']}").status_code == 404,
    }

    # --- search latency
    queries = [("molten rock", "volcanoes", "keyword"), ("printing press", "printing", "keyword"),
               ("community gardens soil", "gardens", "keyword"), ("ελαιοτριβείο", "elies", "keyword"),
               ("ναυτιλία λιμάνια", "nautilia", "keyword"), ("memory sleep", "sleep", "keyword"),
               ("chess opening", "chess", "keyword"), ("satellite radar", "volcanoes", "keyword"),
               ("quiet pools", "rivers", "phrase"), ("movable letters", "printing", "phrase"),
               ("τον χειμώνα", "elies", "phrase")]
    st, ranks = [], []
    for q, key, mode in queries:
        for _ in range(5):
            t0 = time.perf_counter()
            r = teacher.get("/api/v1/search/sources", params={"q": q, "mode": mode, "limit": 20})
            st.append(time.perf_counter() - t0)
            assert r.status_code == 200
        ids = [i["source_id"] for i in r.json()["items"]]
        rank = ids.index(sources[key]["id"]) + 1 if sources[key]["id"] in ids else None
        ranks.append({"query": q, "mode": mode, "expected": key, "rank": rank, "total": r.json()["total"]})
    results["search"] = {"requests": len(st), "median_seconds": round(statistics.median(st), 4),
                         "p95_seconds": round(sorted(st)[int(0.95 * len(st)) - 1], 4),
                         "mrr_at_20": round(sum(1 / x["rank"] for x in ranks if x["rank"]) / len(ranks), 4),
                         "queries": ranks, "ranking": "ts_rank_cd (PostgreSQL), not BM25",
                         "note": "distractors are random draws from the English corpus vocabulary, so query "
                                 "terms (and occasionally phrases) also occur in them by chance"}

    # --- memory of one similarity run (Python allocations, inline job)
    p = work / "mem.txt"
    p.write_text(C.FILLER_EN + " " + C.EN["sleep"] + " " + C.EN["gardens"], encoding="utf-8")
    with open(p, "rb") as fh:
        d = teacher.post("/api/v1/documents/upload", files={"file": (p.name, fh, "text/plain")}).json()
    tracemalloc.start()
    teacher.post(f"/api/v1/documents/{d['id']}/similarity", json={})
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    limits = {"substitutions_every_4th", "translated_el_to_en"}
    lt = [c for c in per_case if c["case"] not in limits]
    l_tp = sum(round(c["truth_words"] * (c["word_recall"] or 0)) for c in lt if c["word_recall"] is not None)
    l_all = sum(c["truth_words"] for c in lt)
    results["cases"] = per_case
    results["summary"] = {
        "cases": len(per_case),
        "word_precision_micro": round(tot_tp / (tot_tp + tot_fp), 4) if tot_tp + tot_fp else None,
        "word_recall_micro_all_cases": round(tot_tp / (tot_tp + tot_fn), 4) if tot_tp + tot_fn else None,
        "word_recall_micro_excluding_known_limits": round(l_tp / l_all, 4) if l_all else None,
        "known_limit_cases": sorted(limits),
        "candidate_recall_expected_sources": round(cand_hit / cand_total, 4) if cand_total else None,
        "approximate_word_precision": round(approx_tp / approx_det, 4) if approx_det else None,
        "score_equals_truth_cases": sum(1 for c in per_case if c["reported_union_words"] == c["truth_words"]),
        "char_offsets_exact_cases": [sum(1 for c in per_case if c["char_offsets_exact"]),
                                     sum(1 for c in per_case if c["char_offsets_exact"] is not None)],
        "similarity_run_seconds": {"median": round(statistics.median(run_times), 4),
                                   "max": round(max(run_times), 4)},
        "similarity_run_peak_python_bytes": peak,
        "corpus_sources": n_sources,
    }
    results["lsh_detection_vs_theory"] = lsh_theory_check()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(results["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
