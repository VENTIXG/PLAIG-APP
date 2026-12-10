"""Unit tests: citations/quotations, match groups, scoring policy and exclusions."""

from __future__ import annotations

import random

import pytest
from ag_similarity.citations import attribute, find_citations, find_quotations, is_bibliography_heading
from ag_similarity.scoring import ExclusionConfig, MatchEvidence, compute_report

# ----------------------------------------------------------------------------- citations


@pytest.mark.parametrize("text,kind,authors,years", [
    ("as shown (Smith, 2020).", "author_date", ["Smith"], ["2020"]),
    ("as shown (Smith & Jones, 2019, p. 4).", "author_date", ["Smith", "Jones"], ["2019"]),
    ("as shown (Smith et al. 2018).", "author_date", ["Smith"], ["2018"]),
    ("όπως (Παπαδόπουλος, 2018).", "author_date", ["Παπαδόπουλος"], ["2018"]),
    ("όπως (Παπαδόπουλος κ.ά., 2019, σ. 12).", "author_date", ["Παπαδόπουλος"], ["2019"]),
    ("όπως (Παπαδόπουλος & Νικολάου, 2021).", "author_date", ["Παπαδόπουλος", "Νικολάου"], ["2021"]),
    ("Smith (2020) argues", "narrative", ["Smith"], ["2020"]),
    ("Ο Γεωργίου (2017) υποστηρίζει", "narrative", ["Γεωργίου"], ["2017"]),
    ("as noted (Smith 45-46).", "mla", ["Smith"], []),
])
def test_author_date_and_mla_citations(text, kind, authors, years):
    cites = find_citations(text)
    assert len(cites) == 1
    c = cites[0]
    assert c.kind == kind and c.authors == authors and c.years == years
    assert text[c.start] in "(" + authors[0][0] or text[c.start:c.end].startswith(authors[0])


def test_numeric_note_and_doi_citations():
    text = "Claim [1, 3]. Another [2–5]. Footnoted.¹² See doi:10.1145/872757.872770. Also (3)."
    kinds = [(c.kind, text[c.start:c.end]) for c in find_citations(text)]
    assert ("numeric", "[1, 3]") in kinds and ("numeric", "[2–5]") in kinds
    assert ("note", "¹²") in kinds
    assert ("doi", "doi:10.1145/872757.872770") in kinds
    assert any(k == "numeric_paren" for k, _ in kinds)


def test_bibliography_headings_en_el():
    for h in ("References", "Bibliography:", "Works Cited", "Βιβλιογραφία", "ΒΙΒΛΙΟΓΡΑΦΙΑ", "Βιβλιογραφικές αναφορές"):
        assert is_bibliography_heading(h)
    assert not is_bibliography_heading("Introduction")


def test_quotation_marks_variants_and_nesting():
    text = 'He said "straight" and “curly” and «η «φράση» με “εμφωλευμένο” κείμενο» and don’t ‘single’.'
    q = {(x.kind, text[x.start:x.end]) for x in find_quotations(text)}
    assert ("straight", '"straight"') in q
    assert ("curly_double", "“curly”") in q
    assert ("curly_single", "‘single’") in q
    assert ("curly_double", "“εμφωλευμένο”") in q
    assert any(k == "guillemet" and v.startswith("«η") for k, v in q)
    assert not any("don" in v for _, v in q)


def test_unclosed_quotation_is_reported():
    text = "Αρχή «χωρίς κλείσιμο εδώ\n\nΝέα παράγραφος."
    qs = find_quotations(text)
    assert [x.kind for x in qs] == ["unclosed"]
    assert qs[0].end == text.index("\n\n")


def _attr(text, passage, **kw):
    s = text.index(passage)
    return attribute(text, s, s + len(passage), find_citations(text), find_quotations(text), **kw)


def test_match_groups():
    p = "the mitochondria is the powerhouse of the cell"
    assert _attr(f"Intro. {p}. End.", p).group == 1
    assert _attr(f"Intro. {p} (Smith, 2020). End.", p, source_authors=["John Smith"]).group == 2
    assert _attr(f'Intro. "{p}". End.', p).group == 3
    a = _attr(f'Intro. "{p}" (Smith, 2020). End.', p, source_authors=["John Smith"], source_year=2020)
    assert (a.group, a.citation_association) == (4, "consistent")


def test_nearby_citation_of_a_different_source_is_uncertain():
    p = "the mitochondria is the powerhouse of the cell"
    a = _attr(f"Intro. {p} (Brown, 2011). End.", p, source_authors=["John Smith"], source_year=2020)
    assert a.citation_association == "inconsistent"
    assert a.group == 5


def test_citation_without_source_metadata_is_unverifiable_not_consistent():
    p = "the mitochondria is the powerhouse of the cell"
    a = _attr(f"Intro. {p} [4]. End.", p)
    assert a.citation_status == "cited_nearby" and a.citation_association == "unverifiable"
    assert a.group == 2


def test_partial_quotation_is_uncertain_and_citation_in_other_paragraph_ignored():
    text = 'Intro "the mitochondria is" the powerhouse of the cell.\n\n(Smith, 2020) next paragraph.'
    s, e = text.index("the mito"), text.index(".\n\n")
    a = attribute(text, s, e, find_citations(text), find_quotations(text), source_authors=["Smith"])
    assert a.quote_status == "partially_quoted" and a.citation_status == "not_detected" and a.group == 5


def test_greek_guillemet_quote_with_greek_citation():
    p = "η γλώσσα είναι ζωντανός οργανισμός"
    text = f"Όπως σημειώνεται, «{p}» (Παπαδόπουλος, 2018). Τέλος."
    a = _attr(text, p, source_authors=["Γιώργος Παπαδόπουλος"], source_year=2018)
    assert (a.quote_status, a.citation_association, a.group) == ("quoted", "consistent", 4)


# ----------------------------------------------------------------------------- scoring


def m(id_, src, a, b, kind="exact", positions=None, **kw):
    return MatchEvidence(id=id_, source_id=src, repository_id=kw.pop("repo", "r1"), kind=kind, q_start=a, q_end=b,
                         matched_positions=positions, **kw)


def test_score_uses_union_not_sum():
    rep = compute_report(1000, [m("a", "A", 0, 150), m("b", "B", 100, 200)], ExclusionConfig())
    assert rep["union_matched_word_count"] == 200
    assert rep["filtered_similarity"] == 20.0
    assert rep["raw_similarity"] == 20.0


def test_zero_eligible_words_is_not_zero_percent():
    rep = compute_report(0, [], ExclusionConfig())
    assert rep["status"] == "NO_ELIGIBLE_WORDS"
    assert rep["filtered_similarity"] is None and rep["raw_similarity"] is None
    rep = compute_report(100, [m("a", "A", 0, 100)], ExclusionConfig(exclude_bibliography=True),
                         bibliography=[(0, 100)])
    assert rep["filtered_similarity"] is None and rep["eligible_word_count"] == 0


def test_bibliography_exclusion_changes_numerator_and_denominator():
    ms = [m("a", "A", 0, 50), m("b", "B", 90, 100)]
    on = compute_report(100, ms, ExclusionConfig(exclude_bibliography=True), bibliography=[(80, 100)])
    off = compute_report(100, ms, ExclusionConfig(), bibliography=[(80, 100)])
    assert (off["union_matched_word_count"], off["eligible_word_count"], off["filtered_similarity"]) == (60, 100, 60.0)
    assert (on["union_matched_word_count"], on["eligible_word_count"], on["filtered_similarity"]) == (50, 80, 62.5)


def test_match_exclusions_change_numerator_only_and_are_reversible():
    ms = [m("a", "A", 0, 20, quote_status="quoted"), m("b", "B", 30, 40, citation_status="cited_nearby"),
          m("c", "C", 50, 55)]
    base = compute_report(100, ms, ExclusionConfig(min_match_words=0))
    assert base["union_matched_word_count"] == 35
    filt = compute_report(100, ms, ExclusionConfig(exclude_quoted=True, exclude_cited=True, min_match_words=8))
    assert filt["union_matched_word_count"] == 0 and filt["eligible_word_count"] == 100
    reasons = {e["match_id"]: e["reasons"] for e in filt["excluded_matches"]}
    assert reasons == {"a": ["quoted"], "b": ["cited"], "c": ["below_min_match_words"]}
    again = compute_report(100, ms, ExclusionConfig(min_match_words=0))
    assert again == base  # evidence unchanged; filters are reversible


def test_primary_source_ranking_and_alternates_survive_primary_exclusion():
    ms = [m("a", "A", 0, 40), m("b", "B", 10, 30), m("c", "C", 0, 25, kind="approximate",
                                                     positions=list(range(0, 25)))]
    rep = compute_report(100, ms, ExclusionConfig())
    cl = rep["clusters"][0]
    assert cl["primary"]["source_id"] == "A"
    assert {x["source_id"] for x in cl["alternates"]} == {"B", "C"}
    rep2 = compute_report(100, ms, ExclusionConfig(excluded_source_ids=["A"]))
    cl2 = rep2["clusters"][0]
    assert cl2["primary"]["source_id"] == "C"  # 25 words beats B's 20
    assert [x["source_id"] for x in cl2["alternates"]] == ["B"]
    assert rep2["union_matched_word_count"] == 30


def test_approximate_counts_only_identical_positions():
    ms = [m("x", "A", 0, 10, kind="approximate", positions=[0, 1, 2, 4, 5, 6, 7, 8, 9])]
    rep = compute_report(50, ms, ExclusionConfig())
    assert rep["approximate_matched_word_count"] == 9 and rep["exact_matched_word_count"] == 0
    rep = compute_report(50, ms, ExclusionConfig(include_approximate=False))
    assert rep["union_matched_word_count"] == 0


def test_role_repository_interval_and_small_source_filters():
    ms = [m("t", "T", 0, 10, source_role="template"), m("d", "D", 20, 30, source_role="previous_draft"),
          m("r", "R", 40, 60, repo="r2"), m("s", "S", 70, 79)]
    cfg = ExclusionConfig(exclude_templates=True, exclude_previous_drafts=True, excluded_repository_ids=["r2"],
                          min_match_words=0, min_source_words=10)
    rep = compute_report(100, ms, cfg)
    assert rep["union_matched_word_count"] == 0
    rep = compute_report(100, ms, ExclusionConfig(min_match_words=0, excluded_intervals=[[0, 5], [45, 100]]))
    assert rep["union_matched_word_count"] == 5 + 10 + 5


def test_scores_stay_within_bounds_randomized():
    rng = random.Random(0)
    for _ in range(200):
        n = rng.randint(1, 300)
        ms = []
        for i in range(rng.randint(0, 12)):
            a = rng.randint(0, n - 1)
            b = rng.randint(a + 1, n)
            ms.append(m(str(i), rng.choice("ABC"), a, b))
        cfg = ExclusionConfig(exclude_bibliography=rng.random() < .5, min_match_words=rng.randint(0, 10))
        rep = compute_report(n, ms, cfg, bibliography=[(n // 2, n)])
        for key in ("filtered_similarity", "raw_similarity"):
            if rep[key] is not None:
                assert 0.0 <= rep[key] <= 100.0
        assert rep["union_matched_word_count"] <= rep["eligible_word_count"]


def test_threshold_boundaries():
    ms = [m("a", "A", 0, 8), m("b", "B", 10, 17)]
    rep = compute_report(100, ms, ExclusionConfig(min_match_words=8))
    assert rep["union_matched_word_count"] == 8
    with pytest.raises(ValueError):
        ExclusionConfig.from_dict({"min_source_percent": 101})
    with pytest.raises(ValueError):
        ExclusionConfig.from_dict({"excluded_intervals": [[5, 1]]})


def test_rounding_never_hides_a_match_or_overstates_coverage():
    """Phase 5 audit: 1 matched word of 300 000 rounded to 0.0 %, 299 999 of 300 000 to 100.0 %."""
    from ag_similarity.scoring import ExclusionConfig, MatchEvidence, compute_report

    n = 300_000
    one = MatchEvidence(id="m1", source_id="s", repository_id=None, kind="exact", q_start=10, q_end=11)
    rep = compute_report(n, [one], ExclusionConfig(min_match_words=0))
    assert rep["union_matched_word_count"] == 1
    assert rep["filtered_similarity"] == 0.01 and rep["raw_similarity"] == 0.01
    almost = MatchEvidence(id="m2", source_id="s", repository_id=None, kind="exact", q_start=1, q_end=n)
    rep = compute_report(n, [almost], ExclusionConfig(min_match_words=0))
    assert rep["union_matched_word_count"] == n - 1
    assert rep["filtered_similarity"] == 99.99
    full = MatchEvidence(id="m3", source_id="s", repository_id=None, kind="exact", q_start=0, q_end=n)
    assert compute_report(n, [full], ExclusionConfig())["filtered_similarity"] == 100.0
    assert compute_report(n, [], ExclusionConfig())["filtered_similarity"] == 0.0
    assert compute_report(0, [], ExclusionConfig())["filtered_similarity"] is None
