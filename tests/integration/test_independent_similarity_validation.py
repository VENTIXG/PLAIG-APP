"""Phase 5: independent validation of the similarity engine (English and Greek).

Fixtures: tests/fixtures/independent_corpus.py (written for Phase 5, not the Phase 2 corpus).
Every expected number is computed independently of the engine: the copied intervals are known by
construction, word counts are whitespace counts (hand-checked in the fixture comments), and the
percentage is round(100 * copied / eligible, 2). Nothing is derived from the engine's own output
except where a test explicitly compares two of the engine's own representations."""

from __future__ import annotations

import unicodedata

import pytest

from tests.fixtures import independent_corpus as C
from tests.integration.test_similarity import add_src, doc_text, matches, mk_repo, run, submit

pytestmark = pytest.mark.integration
W = C.words


def pct(n: int, d: int) -> float:
    return round(100 * n / d, 2)


@pytest.fixture
def bench(world, make_client, tmp_path):
    admin = make_client("admin.a@example.test")
    t = make_client("teacher.a@example.test")
    repo = mk_repo(admin, name="Independent benchmark")
    src = {
        "A": C.PAD_A + C.P["lighthouse"] + " " + C.P["bees"] + " " + C.PAD_A,
        "B": C.PAD_B + C.P["bees"] + " " + C.P["glacier"],
        "C": C.PAD_C + C.P["bridge"] + " " + C.P["market"],
        "COMMON": C.COMMON_SOURCE,
        "EL": C.EL_PAD + C.EL["limani"] + " " + C.EL["vivlio"],
    }
    ids = {k: add_src(admin, repo["id"], tmp_path, k, v, title=k)["id"] for k, v in src.items()}

    def analyse(text, **filters):
        d = submit(t, tmp_path, text)
        r = run(t, d["id"], **({"filters": filters} if filters else {}))
        r = t.get(f"/api/v1/similarity/runs/{r['id']}").json()
        assert r["status"] == "COMPLETED", r
        return d, r

    return {"t": t, "ids": ids, "src": src, "analyse": analyse}


def revise(t, run_id, **filters):
    r = t.post(f"/api/v1/similarity/runs/{run_id}/revisions", json={"filters": filters})
    assert r.status_code in (200, 201), r.text
    return r.json()


def check(rep, copied, total):
    assert rep["eligible_word_count"] == total
    assert rep["document_word_count"] == total
    assert rep["union_matched_word_count"] == copied
    assert rep["filtered_similarity"] == pct(copied, total)
    assert 0 <= rep["union_matched_word_count"] <= rep["eligible_word_count"]


# ----------------------------------------------------------------------------- English


def test_exact_duplicate_is_100_percent(bench):
    text = bench["src"]["C"]
    _, r = bench["analyse"](text)
    check(r["report"], W(text), W(text))
    assert r["report"]["raw_similarity"] == 100.0


def test_no_copied_passage_is_0_percent_and_completed(bench):
    text = " ".join(C.FILLER)
    _, r = bench["analyse"](text)
    check(r["report"], 0, W(text))  # 0 % here is a measured result: sources were compared and none matched
    assert r["report"]["clusters"] == []


def test_known_partial_duplication_and_highlight_offsets(bench):
    text = " ".join([C.FILLER[0], C.FILLER[1], C.P["lighthouse"], C.FILLER[2]])
    d, r = bench["analyse"](text)
    check(r["report"], 26, 16 + 16 + 26 + 15)  # 35.62 %
    assert r["report"]["filtered_similarity"] == 35.62
    raw = doc_text(bench["t"], d["id"])
    spans = {tuple(m["document_offsets"]) for m in matches(bench["t"], r["id"])}
    assert spans == {(raw.index(C.P["lighthouse"]), raw.index(C.P["lighthouse"]) + len(C.P["lighthouse"]) - 1)}


def test_overlapping_matches_from_two_sources_are_counted_once_with_alternates(bench):
    body = " ".join([C.P["lighthouse"], C.P["bees"], C.P["glacier"]])
    text = " ".join([C.FILLER[0], body, C.FILLER[1]])
    _, r = bench["analyse"](text)
    rep = r["report"]
    check(rep, 26 + 21 + 22, 16 + 69 + 16)  # 68.32 %, not (47 + 43) / 101
    per_source = {s["source_id"]: s["matched_words"] for s in rep["sources"]}
    assert per_source == {bench["ids"]["A"]: 26 + 21, bench["ids"]["B"]: 21 + 22}
    assert sum(per_source.values()) > rep["union_matched_word_count"]
    # the bees passage is in both sources: one is primary, the other is preserved as an alternate
    both = {bench["ids"]["A"], bench["ids"]["B"]}
    clusters_with_alt = [c for c in rep["clusters"] if c["alternates"]]
    assert clusters_with_alt
    for c in clusters_with_alt:
        assert {c["primary"]["source_id"], *[a["source_id"] for a in c["alternates"]]} == both


def test_source_exclusion_recalculates_numerator_only(bench):
    text = " ".join([C.FILLER[0], C.P["lighthouse"], C.P["bees"], C.P["glacier"], C.FILLER[1]])
    _, r = bench["analyse"](text)
    total = W(text)
    a, b = bench["ids"]["A"], bench["ids"]["B"]
    rev_b = revise(bench["t"], r["id"], excluded_source_ids=[b])
    assert rev_b["result"]["union_matched_word_count"] == 26 + 21  # bees still attributed to A
    assert rev_b["result"]["eligible_word_count"] == total
    assert rev_b["filtered_similarity"] == pct(47, total)
    rev_a = revise(bench["t"], r["id"], excluded_source_ids=[a])
    assert rev_a["result"]["union_matched_word_count"] == 21 + 22
    rev_ab = revise(bench["t"], r["id"], excluded_source_ids=[a, b])
    assert rev_ab["result"]["union_matched_word_count"] == 0 and rev_ab["filtered_similarity"] == 0.0
    assert rev_ab["raw_similarity"] == pct(69, total)  # raw evidence untouched by exclusions


def test_reordered_paragraphs_are_fully_matched(bench):
    text = C.P["market"] + "\n\n" + C.P["bridge"]  # the source has bridge then market
    _, r = bench["analyse"](text)
    check(r["report"], 22 + 25, 47)


def test_minor_edit_counts_only_identical_words(bench):
    edited = C.P["bridge"].replace("floods", "storms")
    assert edited != C.P["bridge"]
    text = C.FILLER[0] + " " + edited
    _, r = bench["analyse"](text)
    check(r["report"], 25 - 1, 16 + 25)  # the substituted word is never counted


def test_common_terminology_below_minimum_match_length_is_not_counted(bench):
    text = C.FILLER[0] + " In our project " + C.COMMON + " a strong seasonal pattern in attendance."
    _, r = bench["analyse"](text)
    assert r["report"]["union_matched_word_count"] == 0
    assert r["report"]["filtered_similarity"] == 0.0


def test_correctly_cited_quotation_is_counted_raw_and_excludable(bench):
    quote = C.P["market"].rstrip(".")
    text = C.FILLER[0] + ' As one historian wrote, "' + quote + '" (Papadopoulou, 2019). ' + C.FILLER[1]
    _, r = bench["analyse"](text)
    rep = r["report"]
    total = rep["eligible_word_count"]
    assert rep["union_matched_word_count"] == 22
    rev = revise(bench["t"], r["id"], exclude_quoted=True)
    assert rev["result"]["union_matched_word_count"] == 0
    assert rev["result"]["eligible_word_count"] == total  # numerator-only filter
    assert rev["raw_similarity"] == pct(22, total)


def test_bibliography_exclusion_changes_the_denominator_consistently(bench):
    body = C.FILLER[0] + " " + C.P["lighthouse"]
    bib = "References\n\nKeeper, Anna. Lights of the northern coast. Harbour Press, 2015."
    text = body + "\n\n" + bib
    _, r = bench["analyse"](text)
    rep = r["report"]
    rev = revise(bench["t"], r["id"], exclude_bibliography=True)
    res = rev["result"]
    region = res["region_excluded_word_count"]
    assert region > 0
    assert res["eligible_word_count"] == rep["document_word_count"] - region
    assert res["union_matched_word_count"] == 26
    assert rev["filtered_similarity"] == pct(26, res["eligible_word_count"])
    assert res["eligible_word_count"] >= W(body)  # the body is never removed


# ----------------------------------------------------------------------------- Greek


def test_greek_identical_passage(bench):
    text = " ".join([C.EL_FILLER[0], C.EL["limani"], C.EL_FILLER[1]])
    _, r = bench["analyse"](text)
    check(r["report"], 23, 13 + 23 + 12)


def test_greek_uppercase_unaccented_passage_matches_and_highlights_the_original_characters(bench):
    variant = C.strip_greek_accents_upper(C.EL["limani"])
    text = " ".join([C.EL_FILLER[0], variant, C.EL_FILLER[1]])
    d, r = bench["analyse"](text)
    check(r["report"], 23, 48)  # 47.92 %
    raw = doc_text(bench["t"], d["id"])
    (s, e), = {tuple(m["document_offsets"]) for m in matches(bench["t"], r["id"])}
    assert raw[s:e] == variant.rstrip(".")  # highlight on the submitted (uppercase) characters


def test_greek_decomposed_combining_accents_match(bench):
    nfd = unicodedata.normalize("NFD", C.EL["vivlio"])
    assert nfd != C.EL["vivlio"]
    text = C.EL_FILLER[2] + " " + nfd
    d, r = bench["analyse"](text)
    check(r["report"], 19, 14 + 19)
    raw = doc_text(bench["t"], d["id"])
    (s, e), = {tuple(m["document_offsets"]) for m in matches(bench["t"], r["id"])}
    assert unicodedata.normalize("NFC", raw[s:e]) == C.EL["vivlio"].rstrip(".")


def test_greek_final_sigma_variants_match(bench):
    # ς written as σ at word end (a frequent typing variant) must not break the match
    variant = C.EL["limani"].replace("ς ", "σ ")
    assert variant != C.EL["limani"]
    _, r = bench["analyse"](C.EL_FILLER[0] + " " + variant)
    check(r["report"], 23, 13 + 23)


def test_greek_text_without_copying_has_no_false_matches(bench):
    text = " ".join(C.EL_FILLER)
    _, r = bench["analyse"](text)
    check(r["report"], 0, 13 + 12 + 14)


def test_greek_english_mixed_document(bench):
    text = " ".join([C.FILLER[0], C.EL["limani"], C.P["bees"]])
    _, r = bench["analyse"](text)
    check(r["report"], 23 + 21, 16 + 23 + 21)


def test_greek_quotation_marks_and_exclusion(bench):
    quote = C.EL["vivlio"].rstrip(".")
    text = C.EL_FILLER[0] + " Όπως σημειώνεται, «" + quote + "» (Παπαδοπούλου, 2020). " + C.EL_FILLER[1]
    _, r = bench["analyse"](text)
    assert r["report"]["union_matched_word_count"] == 19
    rev = revise(bench["t"], r["id"], exclude_quoted=True)
    assert rev["result"]["union_matched_word_count"] == 0


def test_greek_bibliography_heading_is_a_region(bench):
    body = C.EL_FILLER[0] + " " + C.EL["limani"]
    text = body + "\n\nΒιβλιογραφία\n\nΠαπαδοπούλου, Μ. Τα λιμάνια του Αιγαίου. Αθήνα: Εκδόσεις Θάλασσα, 2018."
    _, r = bench["analyse"](text)
    rev = revise(bench["t"], r["id"], exclude_bibliography=True)
    assert rev["result"]["region_excluded_word_count"] > 0
    assert rev["result"]["union_matched_word_count"] == 23
    assert rev["result"]["eligible_word_count"] >= W(body)
