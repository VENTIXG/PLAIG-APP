"""Train, calibrate and package an ``aidetect-linear-1`` model.

* Training data: ``train.jsonl`` windows of categories human / ai_generated only.
* Model: L2-regularised logistic regression (scikit-learn, liblinear) on the hashed features of
  ``ag_ai_detection.features``; class weights balanced. C is chosen on the VALIDATION split by
  log-loss from a fixed grid.
* Calibration: Platt scaling (1-D logistic regression on the raw decision score) fitted on the
  VALIDATION split.
* Operating thresholds: derived from VALIDATION windows of >= 100 words with the pre-registered
  rule in ml/evaluation/criteria-aidetect-1.json.
* The test split is never read here.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import platform
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import sklearn
from ag_ai_detection.features import FeatureConfig, extract
from ag_ai_detection.model import ARTIFACT_FORMAT
from ag_ai_detection.windows import WindowConfig
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss

CRITERIA = Path(__file__).resolve().parents[1] / "evaluation" / "criteria-aidetect-1.json"
C_GRID = (0.5, 2.0, 8.0)
SEED = 20261210
FCFG = FeatureConfig()


def _feat(text: str) -> tuple[np.ndarray, np.ndarray]:
    v = extract(text, FCFG)
    return np.fromiter(v.keys(), dtype=np.int32, count=len(v)), np.fromiter(v.values(), dtype=np.float32,
                                                                              count=len(v))


def read_windows(path: Path, categories=("human", "ai_generated")) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [w for w in map(json.loads, fh) if w["category"] in categories]


def featurize(texts: list[str], processes: int = 4) -> sp.csr_matrix:
    """Same features as inference (ag_ai_detection.features.extract), packed as float32 CSR."""
    idx_parts: list[np.ndarray] = []
    val_parts: list[np.ndarray] = []
    indptr = np.zeros(len(texts) + 1, dtype=np.int64)
    with Pool(processes) as pool:
        for i, (ix, vx) in enumerate(pool.imap(_feat, texts, chunksize=256)):
            idx_parts.append(ix)
            val_parts.append(vx)
            indptr[i + 1] = indptr[i] + len(ix)
    return sp.csr_matrix((np.concatenate(val_parts), np.concatenate(idx_parts), indptr),
                         shape=(len(texts), FCFG.dim))


def labels(ws: list[dict]) -> np.ndarray:
    return np.array([1 if w["category"] == "ai_generated" else 0 for w in ws], dtype=int)


def platt(scores: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    lr = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000)
    lr.fit(scores.reshape(-1, 1), y)
    return float(lr.coef_[0, 0]), float(lr.intercept_[0])


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-z))


def choose_ai_threshold(p_human: np.ndarray, max_fpr: float, floor: float) -> float:
    """Smallest threshold t (>= floor) with mean(p_human >= t) <= max_fpr."""
    cands = np.unique(np.concatenate([p_human, [floor, 1.0]]))
    for t in cands[cands >= floor]:
        if (p_human >= t).mean() <= max_fpr:
            return float(t)
    return 1.0


def fit_and_package(train: list[dict], val: list[dict], *, name: str, version: str, language: str,
                    out: Path) -> dict:
    """Fit, calibrate, choose thresholds and write the artefact. Returns the training record."""
    criteria = json.loads(CRITERIA.read_text(encoding="utf-8"))
    rule = criteria["operating_point"]
    xtr, ytr = featurize([w["text"] for w in train]), labels(train)
    xva, yva = featurize([w["text"] for w in val]), labels(val)

    fits = []
    for c in C_GRID:
        clf = LogisticRegression(C=c, solver="liblinear", class_weight="balanced", max_iter=2000,
                                 random_state=SEED)
        clf.fit(xtr, ytr)
        loss = log_loss(yva, clf.predict_proba(xva)[:, 1])
        fits.append((loss, c, clf))
        print(f"C={c}: validation log-loss {loss:.4f}", flush=True)
    loss, c_best, clf = min(fits, key=lambda t: t[0])

    raw_va = clf.decision_function(xva)
    pa, pb = platt(raw_va, yva)
    p_va = sigmoid(pa * raw_va + pb)
    long_human = np.array([w["words"] >= 100 and w["category"] == "human" for w in val])
    t_ai = choose_ai_threshold(p_va[long_human], 0.01, 0.80)
    t_low = float(rule["low_threshold"])

    weights = np.zeros(FCFG.dim, dtype=np.float32)
    weights[:] = clf.coef_[0].astype(np.float32)
    training = {
        "datasets": sorted({w["dataset"] for w in train}),
        "train_windows": {"human": int((ytr == 0).sum()), "ai_generated": int((ytr == 1).sum())},
        "validation_windows": {"human": int((yva == 0).sum()), "ai_generated": int((yva == 1).sum())},
        "C": c_best, "C_grid": list(C_GRID), "validation_log_loss_by_C": {str(c): round(lo, 5) for lo, c, _ in fits},
        "solver": "liblinear", "class_weight": "balanced", "seed": SEED,
        "calibration": "platt on validation split", "threshold_rule": rule["ai_threshold_rule"],
        "validation_human_windows_ge100": int(long_human.sum()),
        "sklearn": sklearn.__version__, "numpy": np.__version__, "python": platform.python_version(),
        "criteria": criteria["id"],
    }
    doc = {"format": ARTIFACT_FORMAT, "name": name, "version": version, "languages": [language],
           "task": "ai_writing_detection", "feature_config": FCFG.to_dict(), "window_config": WindowConfig().to_dict(),
           "bias": float(clf.intercept_[0]), "weights_f32_b64": base64.b64encode(weights.tobytes()).decode("ascii"),
           "calibration": {"method": "platt", "a": pa, "b": pb}, "thresholds": {"ai": t_ai, "low": t_low},
           "training": training}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(gzip.compress(json.dumps(doc, sort_keys=True).encode("utf-8"), mtime=0))
    return {**training, "thresholds": {"ai": t_ai, "low": t_low}, "calibration": {"a": pa, "b": pb}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prepared", type=Path, required=True)
    ap.add_argument("--language", default="en")
    ap.add_argument("--name", default="aidetect-en")
    ap.add_argument("--version", default="1.0.0")
    ap.add_argument("--out", type=Path, required=True, help="artefact path (.json.gz)")
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()
    rec = fit_and_package(read_windows(a.prepared / "train.jsonl"), read_windows(a.prepared / "validation.jsonl"),
                          name=a.name, version=a.version, language=a.language, out=a.out)
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(rec, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"C": rec["C"], "thresholds": rec["thresholds"], "calibration": rec["calibration"]}))


if __name__ == "__main__":
    main()
