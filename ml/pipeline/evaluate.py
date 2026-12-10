"""Held-out evaluation of a packaged model against the pre-registered criteria.

The model is applied through the APPLICATION's inference code (ag_ai_detection.model / engine), so
the numbers describe exactly what the application computes. Reads only the test and eval-only
splits. Writes a JSON report (counts and metrics only, never text).

Sections
* window level, in-distribution test (>= 100 words): the gating metrics;
* breakdowns by length bucket, dataset, domain and generator;
* out-of-distribution sets: unseen domains/generator (human FPR, AI recall), paraphrased AI text and
  model-paraphrased human text, each reported separately;
* pseudo-documents: held-out human texts of one domain concatenated to >= 300 words and analysed by
  the engine (document-level false positives); likewise AI-only and synthetic human+AI mixtures.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from ag_ai_detection.engine import analyze
from ag_ai_detection.model import load_artifact
from ag_ai_detection.windows import units_from_text

from .metrics import binary_report

CRITERIA = Path(__file__).resolve().parents[1] / "evaluation" / "criteria-aidetect-1.json"
_MODEL = None


def _init(path: str) -> None:
    global _MODEL
    _MODEL = load_artifact(Path(path))


def _predict(text: str) -> float:
    return _MODEL.predict_text(text)[1]


def _doc(args: tuple[str, str]) -> dict:
    text, lang = args
    r = analyze(text, units_from_text(text, lang), {lang: _MODEL}, min_words=300)
    return {"status": r.status, "indication": (r.summary or {}).get("document_indication"),
            "ai_windows": (r.summary or {}).get("ai_consistent_windows"),
            "windows": (r.summary or {}).get("windows_analyzed")}


def read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(x) for x in fh]


def bucket(words: int) -> str:
    return "050-099" if words < 100 else "100-199" if words < 200 else "200-300+"


def subset_report(ws: list[dict], p: np.ndarray, t: float, key) -> dict:
    groups: dict[str, list[int]] = defaultdict(list)
    for i, w in enumerate(ws):
        groups[key(w)].append(i)
    out = {}
    for g, idx in sorted(groups.items()):
        ii = np.array(idx)
        y = np.array([1 if ws[i]["category"] == "ai_generated" else 0 for i in idx])
        out[g] = binary_report(y, p[ii], t)
    return out


def pseudo_documents(ws: list[dict], category: str, min_words: int, max_words: int) -> list[str]:
    by: dict[tuple, list[dict]] = defaultdict(list)
    for w in ws:
        if w["category"] == category:
            by[(w["dataset"], w["domain"])].append(w)
    docs = []
    for _, items in sorted(by.items()):
        items.sort(key=lambda w: w["wid"])
        cur, n = [], 0
        for w in items:
            cur.append(w["text"])
            n += w["words"]
            if n >= min_words:
                if n <= max_words:
                    docs.append("\n\n".join(cur))
                cur, n = [], 0
    return docs


def mixtures(ws: list[dict], k: int, seed: int) -> list[str]:
    rng = random.Random(seed)  # noqa: S311 - reproducible sampling, not security
    human = pseudo_documents(ws, "human", 300, 700)
    ai = [w["text"] for w in ws if w["category"] == "ai_generated" and w["words"] >= 150]
    rng.shuffle(human)
    rng.shuffle(ai)
    out = []
    for h, a in zip(human[:k], ai[:k], strict=False):
        paras = h.split("\n\n")
        pos = rng.randrange(len(paras) + 1)
        out.append("\n\n".join(paras[:pos] + [a] + paras[pos:]))
    return out


def doc_summary(results: list[dict]) -> dict:
    n = len(results)
    st = defaultdict(int)
    for r in results:
        st[r["status"]] += 1
    found = sum(1 for r in results if r["indication"] == "ai_consistent_passages_found")
    return {"documents": n, "status_counts": dict(st), "ai_consistent_passages_found": found,
            "rate_ai_consistent_passages_found": round(found / n, 4) if n else None}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--artifact", type=Path, required=True)
    ap.add_argument("--prepared", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--language", default="en")
    a = ap.parse_args()
    crit = json.loads(CRITERIA.read_text(encoding="utf-8"))
    req = crit["requirements_per_language"]
    model = load_artifact(a.artifact)
    t = model.thresholds.ai
    test = [w for w in read(a.prepared / "test.jsonl") if w["category"] in ("human", "ai_generated")]
    ood = read(a.prepared / "eval_only.jsonl")
    with Pool(4, initializer=_init, initargs=(str(a.artifact),)) as pool:
        p_test = np.array(pool.map(_predict, [w["text"] for w in test], chunksize=128))
        p_ood = np.array(pool.map(_predict, [w["text"] for w in ood], chunksize=128))
        docs_h = pseudo_documents(test, "human", 300, 900)
        docs_a = pseudo_documents(test, "ai_generated", 300, 900)
        docs_m = mixtures(test, 1000, 7)
        res_h = pool.map(_doc, [(d, a.language) for d in docs_h], chunksize=16)
        res_a = pool.map(_doc, [(d, a.language) for d in docs_a], chunksize=16)
        res_m = pool.map(_doc, [(d, a.language) for d in docs_m], chunksize=16)

    y_test = np.array([1 if w["category"] == "ai_generated" else 0 for w in test])
    long_m = np.array([w["words"] >= 100 for w in test])
    primary = binary_report(y_test[long_m], p_test[long_m], t)
    from .metrics import reliability
    report: dict = {
        "model": {"name": model.name, "version": model.version, "sha256": model.sha256,
                  "thresholds": {"ai": t, "low": model.thresholds.low}},
        "criteria": crit["id"],
        "window_level": {
            "in_distribution_ge100_words": primary,
            "in_distribution_reliability_ge100_words": reliability(y_test[long_m], p_test[long_m]),
            "in_distribution_all_lengths": binary_report(y_test, p_test, t),
            "by_length_bucket": subset_report(test, p_test, t, lambda w: bucket(w["words"])),
            "by_dataset_ge100": subset_report([w for w, m in zip(test, long_m, strict=True) if m], p_test[long_m], t,
                                              lambda w: w["dataset"]),
            "by_domain_ge100": subset_report([w for w, m in zip(test, long_m, strict=True) if m], p_test[long_m], t,
                                             lambda w: f"{w['dataset']}/{w['domain']}"),
            "recall_by_generator_ge100": {
                g: r for g, r in subset_report([w for w, m in zip(test, long_m, strict=True)
                                                if m and w["category"] == "ai_generated"],
                                               p_test[long_m & (y_test == 1)], t, lambda w: w["generator"]).items()},
        },
        "out_of_distribution": {},
        "documents": {"human_pseudo_documents": doc_summary(res_h), "ai_pseudo_documents": doc_summary(res_a),
                      "human_with_one_ai_passage": doc_summary(res_m)},
    }
    for cat in ("human", "ai_generated", "ai_paraphrased", "human_text_ai_paraphrased"):
        idx = np.array([i for i, w in enumerate(ood) if w["category"] == cat and w["words"] >= 100], dtype=int)
        if len(idx) == 0:
            continue
        pp = p_ood[idx]
        flagged = int((pp >= t).sum())
        report["out_of_distribution"][cat] = {
            "windows_ge100": int(len(idx)), "flagged_ai_consistent": flagged,
            "rate_flagged": round(flagged / len(idx), 4),
            "by_domain": {d: round(float((p_ood[[i for i in idx if ood[i]["domain"] == d]] >= t).mean()), 4)
                          for d in sorted({ood[i]["domain"] for i in idx})},
            "note": {"human": "false-positive rate on unseen domains",
                     "ai_generated": "detection rate on unseen domains and an unseen generator (GPT-4)",
                     "ai_paraphrased": "detection rate on GPT-4 text after model paraphrasing (separate category)",
                     "human_text_ai_paraphrased": "rate at which human text rewritten by a model is flagged "
                                                  "(separate category; neither 'human' nor 'ai_generated')"}[cat]}
    ood_h = report["out_of_distribution"].get("human", {})
    idt = req["in_distribution_test"]
    doc_fpr = report["documents"]["human_pseudo_documents"]["rate_ai_consistent_passages_found"]
    checks = {
        "min_human_test_windows": (primary["n_human"], primary["n_human"] >= req["min_human_test_windows"]),
        "min_ai_test_windows": (primary["n_ai"], primary["n_ai"] >= req["min_ai_test_windows"]),
        "in_distribution_fpr": (primary["false_positive_rate"],
                                primary["false_positive_rate"] <= idt["false_positive_rate_max"]),
        "in_distribution_fpr_wilson_upper": (primary["false_positive_rate_wilson95"][1],
                                             primary["false_positive_rate_wilson95"][1]
                                             <= idt["false_positive_rate_wilson95_upper_max"]),
        "roc_auc": (primary["roc_auc"], primary["roc_auc"] >= idt["roc_auc_min"]),
        "ece": (primary["ece_10"], primary["ece_10"] <= idt["expected_calibration_error_max"]),
        "ood_human_fpr": (ood_h.get("rate_flagged"), ood_h.get("rate_flagged") is not None and ood_h["rate_flagged"]
                          <= req["out_of_distribution_human_test"]["false_positive_rate_max"]),
        "pseudo_document_fpr": (doc_fpr, doc_fpr is not None
                                and doc_fpr <= req["pseudo_document_test"]["document_false_positive_rate_max"]),
    }
    report["criteria_checks"] = {k: {"value": v, "pass": bool(ok)} for k, (v, ok) in checks.items()}
    report["validated"] = all(ok for _, ok in checks.values())
    report["validated_languages"] = [a.language] if report["validated"] else []
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"criteria_checks": report["criteria_checks"], "validated": report["validated"]}, indent=1))


if __name__ == "__main__":
    main()
