"""Evaluation metrics (numpy only). Positive class = AI-generated training class (label 1)."""

from __future__ import annotations

import math

import numpy as np


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float | None, float | None]:
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def roc_auc(y: np.ndarray, s: np.ndarray) -> float | None:
    """Mann-Whitney formulation with average ranks for ties."""
    pos, neg = int((y == 1).sum()), int((y == 0).sum())
    if pos == 0 or neg == 0:
        return None
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s), dtype=float)
    sorted_s = s[order]
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and sorted_s[j + 1] == sorted_s[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def pr_auc(y: np.ndarray, s: np.ndarray) -> float | None:
    """Average precision (step-wise area under the precision-recall curve)."""
    pos = int((y == 1).sum())
    if pos == 0 or pos == len(y):
        return None
    order = np.argsort(-s, kind="mergesort")
    yy = y[order]
    tp = np.cumsum(yy)
    precision = tp / np.arange(1, len(yy) + 1)
    return float((precision * yy).sum() / pos)


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float | None:
    if len(y) == 0:
        return None
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    total = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            total += m.sum() / len(y) * abs(p[m].mean() - y[m].mean())
    return float(total)


def reliability(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    out = []
    for b in range(bins):
        m = idx == b
        out.append({"bin": [round(float(edges[b]), 2), round(float(edges[b + 1]), 2)], "n": int(m.sum()),
                    "mean_p": round(float(p[m].mean()), 4) if m.any() else None,
                    "observed_ai_rate": round(float(y[m].mean()), 4) if m.any() else None})
    return out


def _r(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(float(x), nd)


def binary_report(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    """Metrics at the operating point plus threshold-free metrics. Works when one class is absent
    (then only the defined metrics are reported)."""
    y = np.asarray(y, dtype=int)
    p = np.asarray(p, dtype=float)
    pred = p >= threshold
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    tn = int((~pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum())
    n_pos, n_neg = tp + fn, fp + tn
    fpr = fp / n_neg if n_neg else None
    lo, hi = wilson(fp, n_neg)
    rec = tp / n_pos if n_pos else None
    prec = tp / (tp + fp) if (tp + fp) else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else (0.0 if prec is not None and rec is not None else None)
    rlo, rhi = wilson(tp, n_pos)
    return {
        "n_human": n_neg, "n_ai": n_pos, "threshold": _r(threshold),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "accuracy": _r((tp + tn) / len(y)) if len(y) else None,
        "precision": _r(prec), "recall": _r(rec), "f1": _r(f1),
        "false_positive_rate": _r(fpr), "false_positive_rate_wilson95": [_r(lo), _r(hi)],
        "false_negative_rate": _r(fn / n_pos) if n_pos else None, "recall_wilson95": [_r(rlo), _r(rhi)],
        "roc_auc": _r(roc_auc(y, p)), "pr_auc": _r(pr_auc(y, p)),
        "ece_10": _r(ece(y, p)), "brier": _r(float(((p - y) ** 2).mean())) if len(y) else None,
    }
