"""Unit tests for the pure similarity algorithms (no database)."""

from __future__ import annotations

import os
import random
import subprocess
import sys

import pytest
from ag_similarity.approximate import ApproxParams, find_approximate_matches, smith_waterman
from ag_similarity.engine import EngineParams, compare_tokens
from ag_similarity.fingerprint import (
    MERSENNE_61,
    FingerprintConfig,
    kgram_hash,
    rolling_hashes,
    winnow,
    winnow_naive,
)
from ag_similarity.intervals import intersect, subtract, total_length, union
from ag_similarity.matching import find_exact_matches
from ag_similarity.minhash import MinHashConfig, band_keys, estimate_jaccard, exact_jaccard, signature
from ag_similarity.tokens import char_shingles, similarity_tokens, token_id

WORDS = ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau "
         "upsilon phi chi psi omega one two three four five six seven eight nine ten").split()


def filler(rng: random.Random, n: int) -> list[str]:
    return [rng.choice(WORDS) + str(rng.randint(0, 999)) for _ in range(n)]


# ----------------------------------------------------------------------------- tokens


def test_tokens_keep_original_offsets_greek_and_english():
    text = "Η  ΕΛΛΗΝΙΚΉ γλώσσα, «αρχαία»· Café ﬁnal pla​giarism!"
    toks = similarity_tokens(text)
    assert [t.norm for t in toks] == ["η", "ελληνικη", "γλωσσα", "αρχαια", "cafe", "final", "plagiarism"]
    for t in toks:
        assert 0 <= t.start < t.end <= len(text)
    assert text[toks[1].start:toks[1].end] == "ΕΛΛΗΝΙΚΉ"
    assert text[toks[5].start:toks[5].end] == "ﬁnal"
    assert text[toks[6].start:toks[6].end] == "pla​giarism"


def test_greek_final_sigma_and_accent_variants_share_ids():
    a = similarity_tokens("Ο λόγος της ΠΟΛΗΣ")
    b = similarity_tokens("ο λογος τησ πόλης")
    assert [t.norm for t in a] == [t.norm for t in b]
    assert [token_id(t.norm) for t in a] == [token_id(t.norm) for t in b]


def test_token_ids_are_stable_across_processes():
    code = (f"import sys; sys.path[:0]={sys.path!r}; from ag_similarity.tokens import token_id; "
            "print(token_id('γλώσσα'), token_id('plagiarism'))")
    outs = set()
    for seed in ("0", "12345"):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        outs.add(subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                                check=True).stdout.strip())
    assert len(outs) == 1
    assert outs.pop() == f"{token_id('γλώσσα')} {token_id('plagiarism')}"


def test_char_shingles_map_to_original():
    text = "Ab  cd"
    sh = char_shingles(text, 3)
    assert sh and all(0 <= s.start < s.end <= len(text) for s in sh)
    with pytest.raises(ValueError):
        char_shingles(text, 0)


# ----------------------------------------------------------------------------- rolling hash


def test_rolling_hash_equals_direct_hash_and_fits_bigint():
    rng = random.Random(7)
    ids = [rng.getrandbits(64) for _ in range(300)]
    for k in (1, 2, 5, 8):
        hs = rolling_hashes(ids, k)
        assert len(hs) == len(ids) - k + 1
        for i in (0, 1, 50, len(hs) - 1):
            assert hs[i] == kgram_hash(ids[i:i + k])
        assert all(0 <= h < MERSENNE_61 < 2 ** 63 for h in hs)
    assert rolling_hashes(ids[:3], 5) == []


def test_rolling_hash_depends_on_order():
    assert kgram_hash([1, 2, 3]) != kgram_hash([3, 2, 1])


def test_config_version_changes_with_parameters():
    a, b = FingerprintConfig(), FingerprintConfig(k=6)
    assert a.config_version != b.config_version
    assert a.guarantee_threshold == 8
    with pytest.raises(ValueError):
        FingerprintConfig(k=0)


# ----------------------------------------------------------------------------- winnowing


@pytest.mark.parametrize("seed", range(40))
def test_winnow_matches_reference_implementation_with_ties(seed):
    rng = random.Random(seed)
    hashes = [rng.randint(0, 4) for _ in range(rng.randint(0, 80))]  # tiny alphabet -> many ties
    for w in (1, 2, 3, 4, 7):
        assert winnow(hashes, w) == winnow_naive(hashes, w)


def test_winnow_every_window_contains_a_selected_fingerprint():
    rng = random.Random(3)
    hashes = [rng.getrandbits(40) for _ in range(500)]
    w = 4
    pos = {f.pos for f in winnow(hashes, w)}
    for start in range(len(hashes) - w + 1):
        assert any(start <= p < start + w for p in pos)


def test_winnow_guarantee_threshold_shared_sequences_share_a_fingerprint():
    cfg = FingerprintConfig(k=5, w=4)
    rng = random.Random(11)
    for _ in range(30):
        shared = filler(rng, cfg.guarantee_threshold)
        a = filler(rng, 40) + shared + filler(rng, 40)
        b = filler(rng, 25) + shared + filler(rng, 55)
        fa = {f.hash for f in winnow(rolling_hashes([token_id(t) for t in a], cfg.k), cfg.w)}
        fb = {f.hash for f in winnow(rolling_hashes([token_id(t) for t in b], cfg.k), cfg.w)}
        assert fa & fb


def test_winnow_short_inputs():
    assert winnow([], 4) == []
    fps = winnow([5, 3, 3], 4)
    assert len(fps) == 1 and fps[0].hash == 3 and fps[0].pos == 2  # rightmost minimum
    with pytest.raises(ValueError):
        winnow([1], 0)


def test_winnow_density_close_to_theory():
    rng = random.Random(5)
    hashes = [rng.getrandbits(61) for _ in range(20000)]
    w = 4
    density = len(winnow(hashes, w)) / len(hashes)
    assert abs(density - 2 / (w + 1)) < 0.02


# ----------------------------------------------------------------------------- exact matching


def test_exact_match_detects_controlled_insertion_with_exact_boundaries():
    rng = random.Random(1)
    src = filler(rng, 200)
    inserted = src[60:90]
    q = filler(rng, 50) + inserted + filler(rng, 50)
    runs, stats = find_exact_matches(q, src, 5)
    assert [(r.q_start, r.q_end, r.s_start, r.s_end) for r in runs] == [(50, 80, 60, 90)]
    assert stats.collisions == 0


def test_hash_collisions_are_never_accepted():
    q = "a b c d e f g h".split()
    s = "z y x w v u t s".split()
    runs, stats = find_exact_matches(q, s, 3, hash_fn=lambda gram: 42)  # every k-gram collides
    assert runs == []
    assert stats.collisions > 0 and stats.verified_seeds == 0


def test_collision_does_not_hide_real_match():
    q = "x1 x2 a b c d e x3".split()
    s = "y1 a b c d e y2 y3".split()
    runs, stats = find_exact_matches(q, s, 3, hash_fn=lambda gram: 1)
    assert [(r.q_start, r.q_end, r.s_start, r.s_end) for r in runs] == [(2, 7, 1, 6)]
    assert stats.collisions > 0


def test_repeated_and_reordered_passages():
    rng = random.Random(2)
    p1, p2 = filler(rng, 20), filler(rng, 20)
    src = p1 + filler(rng, 10) + p2
    q = p2 + filler(rng, 5) + p1 + p1
    runs, _ = find_exact_matches(q, src, 5)
    spans = sorted((r.q_start, r.q_end, r.s_start) for r in runs)
    assert spans == [(0, 20, 30), (25, 45, 0), (45, 65, 0)]


def test_min_tokens_filter_keeps_only_long_runs():
    q = "a b c d e f x g h i j k".split()
    s = "a b c d e f y g h i j k".split()
    runs, _ = find_exact_matches(q, s, 3, min_tokens=6)
    assert [(r.q_start, r.q_end) for r in runs] == [(0, 6)]


# ----------------------------------------------------------------------------- approximate


def test_smith_waterman_records_edit_operations():
    q = "the quick brown fox jumps over the lazy sleeping dog today".split()
    s = "the quick red fox jumps over the lazy dog today".split()
    al = smith_waterman(q, s)
    assert al is not None
    assert al.substituted == [(2, 2)]
    assert al.inserted_q == [8]  # "sleeping" only in the query
    assert "brown" not in [q[i] for i in al.matched_q]
    assert "sleeping" not in [q[i] for i in al.matched_q]
    assert len(al.matched_q) == 9


def test_approximate_matching_counts_only_identical_words():
    rng = random.Random(4)
    src = filler(rng, 60)
    q = list(src[10:40])
    q[5] = "CHANGED"
    q[17] = "ALTERED"
    del q[25]
    q = filler(rng, 10) + q + filler(rng, 10)
    aligns = find_approximate_matches(q, src, ApproxParams())
    assert len(aligns) == 1
    al = aligns[0]
    assert len(al.substituted) == 2 and len(al.deleted_s) == 1
    assert all(q[i] not in ("CHANGED", "ALTERED") for i in al.matched_q)
    assert len(al.matched_q) == 27
    assert al.identity >= 0.8


def test_engine_reports_exact_and_approximate_with_offsets_greek():
    src = ("Η ελληνική γλώσσα είναι μία από τις αρχαιότερες γλώσσες του κόσμου με συνεχή γραπτή παράδοση "
           "τριών χιλιάδων ετών. Επιπλέον αποτελεί τη βάση πολλών επιστημονικών όρων.")
    q = ("Εισαγωγή. Η ΕΛΛΗΝΙΚΗ γλωσσα ειναι μια από τις αρχαιότερες γλώσσες του κόσμου, με συνεχή γραπτή "
         "παράδοση τριών χιλιάδων ετών! Επίσης αποτελεί τη βάση πολλών επιστημονικών όρων.")
    res = compare_tokens(similarity_tokens(q), similarity_tokens(src), EngineParams())
    exact = [m for m in res.matches if m.kind == "exact"]
    approx = [m for m in res.matches if m.kind == "approximate"]
    assert exact[0].matched_words == 18
    assert q[exact[0].q_char_start:exact[0].q_char_end].startswith("Η ΕΛΛΗΝΙΚΗ")
    assert src[exact[0].s_char_start:exact[0].s_char_end].endswith("ετών")
    assert approx and approx[0].alignment["substituted"]
    for m in res.matches:
        assert 0 <= m.q_char_start < m.q_char_end <= len(q)
        assert 0 <= m.s_char_start < m.s_char_end <= len(src)


def test_unrelated_texts_produce_no_matches():
    rng = random.Random(9)
    res = compare_tokens(similarity_tokens(" ".join(filler(rng, 300))), similarity_tokens(" ".join(filler(rng, 300))))
    assert res.matches == []


# ----------------------------------------------------------------------------- intervals


def test_interval_union_counts_overlap_once():
    a, b = (0, 150), (100, 200)
    assert total_length([a, b]) == 200
    assert 100 * total_length([a, b]) / 1000 == 20.0


def test_interval_operations():
    assert union([(5, 7), (0, 2), (2, 3), (6, 9), (4, 4)]) == [(0, 3), (5, 9)]
    assert intersect([(0, 10)], [(2, 3), (8, 12)]) == [(2, 3), (8, 10)]
    assert subtract([(0, 10)], [(2, 3), (8, 12)]) == [(0, 2), (3, 8)]


# ----------------------------------------------------------------------------- minhash


def test_minhash_is_deterministic_and_estimates_jaccard():
    rng = random.Random(21)
    base = {rng.getrandbits(61) for _ in range(2000)}
    other = set(list(base)[:1200]) | {rng.getrandbits(61) for _ in range(800)}
    cfg = MinHashConfig(num_perm=256, bands=64)
    s1, s2 = signature(base, cfg), signature(other, cfg)
    assert s1 == signature(set(base), cfg)
    assert abs(estimate_jaccard(s1, s2) - exact_jaccard(base, other)) < 0.1
    assert len(band_keys(s1, cfg)) == 64
    assert all(-(2 ** 63) <= k < 2 ** 63 for k in band_keys(s1, cfg))
    assert signature(set(), cfg) is None
    with pytest.raises(ValueError):
        MinHashConfig(num_perm=100, bands=32)
