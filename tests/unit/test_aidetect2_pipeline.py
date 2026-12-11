"""The aidetect-2 pipeline: windowing, split rule, the pre-registered threshold rule and the criteria checks.

All scores below are synthetic TEST FIXTURES (hand-made numbers), not detector output.
"""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")

from ml.pipeline.aidetect2 import (  # noqa: E402
    EPS,
    choose_score_threshold,
    evaluate_language,
    sigmoid,
    split_of,
    window,
)


def test_window_bounds_and_greek_sentence_cut():
    assert window("λέξη " * 99) is None
    w = window("λέξη " * 150)
    assert w is not None and len(w.split()) == 150
    long = ("Η πρόταση αυτή έχει δέκα λέξεις για τον έλεγχο. " * 40).strip()
    cut = window(long)
    assert cut.endswith(".") and 100 <= len(cut.split()) <= 300


def test_split_rule_is_the_pre_registered_hash_rule():
    assert split_of("00000000" + "f" * 56) == "dev"  # 0 % 100 < 50
    assert split_of(format(99, "08x") + "0" * 56) == "test"  # 99 % 100 >= 50


def test_threshold_is_lowest_meeting_pooled_and_per_source_limits():
    # 400 human scores from two sources; source b has its 5 highest scores above every score of a.
    a = np.linspace(-1.0, -0.6, 300)
    b = np.concatenate([np.linspace(-1.0, -0.7, 95), np.array([-0.5, -0.45, -0.4, -0.35, -0.3])])
    s = np.concatenate([a, b])
    src = ["a"] * 300 + ["b"] * 100
    t, fpr = choose_score_threshold(s, src, pooled_max=0.005, per_source_max=0.01)
    # pooled <= 0.005 allows 2 of 400; per source b <= 0.01 allows 1 of 100 -> only -0.3 may be flagged
    assert t == pytest.approx(-0.35 + EPS)
    assert fpr["per_source"]["b"] == pytest.approx(0.01)
    assert fpr["per_source"]["a"] == 0.0
    assert (s >= t).sum() == 1


def test_threshold_rule_returns_lowest_when_nothing_needs_excluding():
    s = np.array([-1.0, -0.9, -0.8])
    t, fpr = choose_score_threshold(s, ["a"] * 3, pooled_max=0.5, per_source_max=0.5)
    assert t == pytest.approx(-0.9 + EPS) and fpr["pooled"] == pytest.approx(1 / 3)


CRIT = {
    "requirements_per_language": {
        "min_human_test_windows": 4, "min_ai_test_windows": 2,
        "calibration_sources_test": {"pooled_human_false_positive_rate_max": 0.01,
                                     "pooled_human_false_positive_rate_wilson95_upper_max": 0.9,
                                     "expected_calibration_error_max": 0.5},
        "every_human_source_test": {"false_positive_rate_max": 0.03},
        "all_human_test_pooled_false_positive_rate_max": 0.02,
        "all_sources_roc_auc_min": 0.9,
        "all_ai_test_recall_at_operating_point_min": 0.5,
        "pseudo_document_test": {"document_false_positive_rate_max": 0.05},
    }
}
ART = {"thresholds": {"ai": 0.9, "low": 0.2}, "calibration": {"a": 10.0, "b": 0.0}}


def _w(i, cat, source, kind, group="g", words=150):
    return {"id": f"{i:04d}", "cat": cat, "source": source, "kind": kind, "generator": "human" if cat == "human"
            else "gen-x", "group": f"{group}{i}", "era": "e", "words": words}


def test_evaluate_language_fixture_pass_and_fail():
    ws = [_w(i, "human", "h1", "calibration_human") for i in range(6)]
    ws += [_w(10 + i, "ai", "a1", "calibration_ai") for i in range(4)]
    s = np.array([-0.5] * 6 + [0.5] * 4)  # p = sigmoid(10 s): humans ~0.007, AI ~0.993
    out = evaluate_language(ws, s, ART, CRIT, None)
    assert out["passed"] is True
    assert out["all_sources"]["roc_auc"] == 1.0
    assert out["pseudo_documents"]["pooled"]["n"] == 2
    # one human window above the AI threshold fails the pooled and document limits
    s2 = s.copy()
    s2[0] = 0.5
    out2 = evaluate_language(ws, s2, ART, CRIT, None)
    assert out2["passed"] is False
    assert out2["checks"]["all_human_pooled_fpr"] is False
    assert out2["pseudo_documents"]["pooled"]["k"] == 1
    assert float(sigmoid(np.array([0.5 * 10]))[0]) >= ART["thresholds"]["ai"]


def test_same_prompt_pairs_are_matched_by_group():
    ws = [_w(0, "human", "el-civics-textbook", "held_out_human", group="q")]
    ws += [_w(0, "ai", "el-civics-chatgpt", "held_out_ai", group="q")]
    ws[1]["id"] = "x1"
    ws += [_w(i, "human", "h1", "calibration_human") for i in range(1, 5)]
    ws += [_w(10, "ai", "a1", "calibration_ai")]
    s = np.array([-0.5, 0.5, -0.5, -0.5, -0.5, -0.5, 0.5])
    out = evaluate_language(ws, s, ART, CRIT, None)
    pairs = out["same_prompt_pairs"]
    assert pairs["n_pairs"] == 1 and pairs["ai_answer_scored_higher"] == 1.0
    assert pairs["human_not_flagged_and_ai_flagged"] == 1
