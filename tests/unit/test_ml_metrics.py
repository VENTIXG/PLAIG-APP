"""Evaluation metrics used for the validation decision, checked against hand-computed values and
scikit-learn (when the optional `ml` dependency group is installed)."""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")

from ml.pipeline.metrics import binary_report, ece, pr_auc, roc_auc, wilson  # noqa: E402
from ml.pipeline.train import choose_ai_threshold  # noqa: E402


def test_wilson_interval():
    lo, hi = wilson(0, 100)
    assert lo == 0.0 and 0.03 < hi < 0.04  # rule of three territory
    lo, hi = wilson(50, 100)
    assert lo < 0.5 < hi and abs((lo + hi) / 2 - 0.5) < 1e-9
    assert wilson(0, 0) == (None, None)


def test_roc_auc_handles_ties_and_matches_sklearn():
    y = np.array([0, 0, 1, 1])
    assert roc_auc(y, np.array([0.1, 0.4, 0.35, 0.8])) == pytest.approx(0.75)
    assert roc_auc(y, np.array([0.5, 0.5, 0.5, 0.5])) == pytest.approx(0.5)
    assert roc_auc(np.array([1, 1]), np.array([0.2, 0.3])) is None
    metrics = pytest.importorskip("sklearn.metrics")
    rng = np.random.default_rng(1)
    yy = rng.integers(0, 2, 500)
    ss = rng.random(500) + yy * 0.3
    assert roc_auc(yy, ss) == pytest.approx(metrics.roc_auc_score(yy, ss))
    assert pr_auc(yy, ss) == pytest.approx(metrics.average_precision_score(yy, ss))


def test_ece_zero_for_perfect_calibration_and_report_counts():
    y = np.array([0] * 90 + [1] * 10)
    p = np.full(100, 0.1)
    assert ece(y, p) == pytest.approx(0.0)
    r = binary_report(np.array([0, 0, 0, 1, 1]), np.array([0.1, 0.95, 0.2, 0.9, 0.3]), 0.9)
    assert (r["tp"], r["fp"], r["tn"], r["fn"]) == (1, 1, 2, 1)
    assert r["false_positive_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert r["false_negative_rate"] == pytest.approx(0.5)


def test_threshold_rule_respects_fpr_and_floor():
    p_human = np.linspace(0, 1, 1001)
    t = choose_ai_threshold(p_human, 0.01, 0.80)
    assert (p_human >= t).mean() <= 0.01 and t >= 0.80
    assert choose_ai_threshold(np.zeros(100), 0.01, 0.80) == pytest.approx(0.80)
