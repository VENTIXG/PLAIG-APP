"""Greek feasibility study: can the available public Greek data support a VALID evaluation?

No public Greek dataset pairs human and machine-generated texts written for the same prompts or in
the same genre (see ml/datasets/README.md). The available Greek sources differ in genre:

* human: legislation (el-legal-human), encyclopedia articles (el-wikipedia-human);
* machine: instruction-following answers (el-gpt4-selfinstruct: GPT-4; el-eu-instruct: unknown).

This script trains the SAME pipeline (ml/pipeline/train.fit_and_package) on legal-human vs
eu-instruct-AI and then measures, through the application's inference code:

1. an "in-distribution" test on held-out legal / eu-instruct windows — expected to look good,
   because genre alone separates the classes;
2. human windows of a genre absent from training (Wikipedia) — the false-positive rate that
   matters for students;
3. AI windows from another generator/source (GPT-4 self-instruct);
4. the English model (if given) applied to Greek windows (cross-lingual transfer).

The output is a feasibility report, not a validation: the model trained here is written to a
scratch path, never to ml/artifacts, and is never registered.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from ag_ai_detection.model import load_artifact

from .metrics import binary_report
from .train import fit_and_package

_MODEL = None


def _init(path: str) -> None:
    global _MODEL
    _MODEL = load_artifact(Path(path))


def _predict(text: str) -> float:
    return _MODEL.predict_text(text)[1]


def _split(group: str) -> str:
    b = int(hashlib.sha256(group.encode()).hexdigest(), 16) % 100
    return "train" if b < 70 else "validation" if b < 85 else "test"


def score(artifact: Path, texts: list[str]) -> np.ndarray:
    with Pool(4, initializer=_init, initargs=(str(artifact),)) as pool:
        return np.array(pool.map(_predict, texts, chunksize=128))


def flag_rate(p: np.ndarray, t: float) -> dict:
    n = len(p)
    k = int((p >= t).sum())
    return {"windows": n, "flagged_ai_consistent": k, "rate": round(k / n, 4) if n else None}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prepared", type=Path, required=True, help="prepared Greek directory (eval_only.jsonl)")
    ap.add_argument("--scratch", type=Path, required=True, help="where the feasibility model is written")
    ap.add_argument("--english-artifact", type=Path)
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()
    with (a.prepared / "eval_only.jsonl").open(encoding="utf-8") as fh:
        ws = [json.loads(x) for x in fh]
    counts: dict[str, int] = {}
    for w in ws:
        counts[f"{w['dataset']}/{w['category']}"] = counts.get(f"{w['dataset']}/{w['category']}", 0) + 1
    pair = [w for w in ws if w["dataset"] in ("el-legal-human", "el-eu-instruct")]
    for w in pair:
        w["split"] = _split(w["group"])
    train = [w for w in pair if w["split"] == "train"]
    val = [w for w in pair if w["split"] == "validation"]
    test = [w for w in pair if w["split"] == "test" and w["words"] >= 100]
    art = a.scratch / "greek-feasibility-NOT-FOR-USE.json.gz"
    rec = fit_and_package(train, val, name="greek-feasibility-NOT-FOR-USE", version="0", language="el", out=art)
    t = rec["thresholds"]["ai"]

    wiki = [w["text"] for w in ws if w["dataset"] == "el-wikipedia-human" and w["words"] >= 100]
    gpt4 = [w["text"] for w in ws if w["dataset"] == "el-gpt4-selfinstruct" and w["words"] >= 100]
    p_test = score(art, [w["text"] for w in test])
    y_test = np.array([1 if w["category"] == "ai_generated" else 0 for w in test])
    report = {
        "purpose": "feasibility study; NOT a validation; the model is not packaged or registered",
        "windows_by_source": counts,
        "feasibility_model": {"trained_on": "el-legal-human (human) vs el-eu-instruct (AI), grouped 70/15/15 split",
                              **{k: rec[k] for k in ("train_windows", "validation_windows", "C", "thresholds")}},
        "results": {
            "same_sources_held_out_ge100": binary_report(y_test, p_test, t),
            "unseen_genre_human_wikipedia_ge100": flag_rate(score(art, wiki), t),
            "unseen_generator_ai_gpt4_selfinstruct_ge100": flag_rate(score(art, gpt4), t),
        },
    }
    if a.english_artifact:
        en = load_artifact(a.english_artifact)
        te = en.thresholds.ai
        legal = [w["text"] for w in ws if w["dataset"] == "el-legal-human" and w["words"] >= 100]
        report["english_model_on_greek"] = {
            "model": f"{en.name} {en.version}", "threshold": te,
            "human_wikipedia": flag_rate(score(a.english_artifact, wiki), te),
            "human_legal": flag_rate(score(a.english_artifact, legal), te),
            "ai_gpt4_selfinstruct": flag_rate(score(a.english_artifact, gpt4), te),
        }
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(report["results"], indent=1))
    if "english_model_on_greek" in report:
        print(json.dumps(report["english_model_on_greek"], indent=1))


if __name__ == "__main__":
    main()
