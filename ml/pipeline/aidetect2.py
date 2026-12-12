"""The ``aidetect-2`` pipeline: windows, token statistics, fitting and held-out evaluation.

Subcommands:

* ``pool DATA_DIR OUT.parquet``: builds one window (100-300 words) per source document from the files
  of the dataset manifests, with ``split`` = dev/test by hash of the document group. The rules are in
  ml/evaluation/criteria-aidetect-2.json. Text stays in the local parquet file and is never committed.
* ``score POOL SELECTION.json OUT.jsonl --observer DIR --performer DIR``: computes the ``lmstats-1``
  token statistics of the selected windows with the application's own code
  (``ag_ai_detection.lmstats``). Resumable.
* ``fit POOL FEATS.jsonl --config LMPAIR.json --models-dir DIR --out-dir DIR --report FIT.json``: per language,
  from DEV windows of the calibration sources only, Platt calibration of the Binoculars score and the
  pre-registered threshold rule; writes one artefact per language (format ``aidetect-lm-1``).
* ``evaluate POOL FEATS.jsonl --artifact A.json ... --report EVAL.json``: TEST windows against the
  pre-registered criteria (counts and metrics only, never text).

The detector is the Binoculars score alone (``s = -bino``, higher is more AI-like). No feature is
learned from the data: the score is fixed by the method, only its calibration (two Platt parameters) and the
threshold are fitted, which limits the researcher degrees of freedom on small development data.

Labels come from the datasets' documentation (see each manifest); nothing is inferred from detector output.
"""

from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import io
import json
import re
from pathlib import Path

CRITERIA = Path(__file__).resolve().parents[1] / "evaluation" / "criteria-aidetect-2.json"
WORD = re.compile(r"\S+")


def h(*p: str) -> str:
    return hashlib.sha256("\x1f".join(p).encode()).hexdigest()


def split_of(group: str) -> str:
    return "dev" if int(group[:8], 16) % 100 < 50 else "test"


def window(text: str | None, lo: int = 100, hi: int = 300) -> str | None:
    """The first window of a text: the whole text if it has lo..hi words, else cut at the last sentence end
    before ``hi`` words (or at ``hi`` words)."""
    t = re.sub(r"[ \t]+", " ", (text or "").strip())
    words = list(WORD.finditer(t))
    if len(words) < lo:
        return None
    if len(words) <= hi:
        return t
    cut = t[:words[hi - 1].end()]
    m = list(re.finditer(r"[.!;?…»\)]\s", cut))
    if m and m[-1].end() > len(cut) * 0.5:
        cut = cut[:m[-1].end()]
    return cut.strip() if len(WORD.findall(cut)) >= lo else None


# ------------------------------------------------------------------------------------------- pool
def build_pool(raw: Path) -> list[dict]:  # noqa: C901 - one loader block per source, kept explicit
    import pandas as pd
    import pyarrow.parquet as pq
    import zstandard

    csv.field_size_limit(2**31 - 1)  # long TSV fields (pandas' python engine); sys.maxsize overflows on Windows
    out: list[dict] = []

    def add(text, lang, cat, source, genre, gen, group, era) -> bool:
        w = window(text)
        if w is None:
            return False
        out.append(dict(id=h(source, group, w[:64]), lang=lang, cat=cat, source=source, genre=genre, generator=gen,
                        group=group, split=split_of(group), era=era, words=len(WORD.findall(w)), text=w))
        return True

    def zst(p):
        with open(p, "rb") as fh:
            stream = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(fh), encoding="utf-8")
            return [json.loads(line) for line in stream if line.strip()]

    # Greek, human
    t = pq.read_table(raw / "el_wikipedia_20231101_shard2.parquet", columns=["id", "text"]).to_pydict()
    k = 0
    for wid, txt in sorted(zip(t["id"], t["text"], strict=True), key=lambda r: h("wiki", r[0])):
        if k >= 1500:
            break
        k += add(txt, "el", "human", "el-wikipedia", "encyclopedia", "human", h("el-wiki", wid), "2023-11 dump")
    t = pq.read_table(raw / "el_legal_test.parquet", columns=["text"]).column("text").to_pylist()
    k = 0
    for i in sorted(range(len(t)), key=lambda i: h("legal", str(i))):
        if k >= 1000:
            break
        k += add(t[i], "el", "human", "el-legal", "legislation", "human", h("el-legal", str(i)), "pre-2022")
    for f in sorted(glob.glob(str(raw / "ilsp__scipar_parallel_docs/en-el/*.tsv"))):
        repo = f.split("/")[-1].split("_doc_pairs")[0]
        df = pd.read_csv(f, sep="\t", quoting=3, engine="python", on_bad_lines="skip")
        df = df.loc[sorted(df.index, key=lambda i: h(repo, str(df.at[i, "index"])))]
        k = j = 0
        for _, r in df.iterrows():
            if k >= 300 and j >= 300:
                break
            g = h("scipar", repo, str(r["index"]))
            if k < 300:
                k += add(str(r["abstract_L2"]), "el", "human", "el-scipar", "thesis-abstract", "human", g, "<=2021")
            if j < 300:
                j += add(str(r["abstract_L1"]), "en", "human", "en-scipar-nonnative", "thesis-abstract", "human", g,
                         "<=2021")
    for f in ("greek_reddit_test.csv", "greek_reddit_val.csv"):
        df = pd.read_csv(raw / "IMISLab__GreekReddit" / f)
        for _, r in df.iterrows():
            pre = int(r["id"], 36) < int("yxa000", 36)  # reddit base-36 ids: below this, before ~November 2022
            add(str(r["text"]), "el", "human", "el-greekreddit", "social", "human", h("greekreddit", r["id"]),
                "pre-2022-11" if pre else "post-2022-11")
    df = pd.read_csv(raw / "IMISLab__DemosQA/DemosQA.csv")
    for _, r in df.iterrows():
        for j, a in enumerate(re.split(r"(?m)^\s*[ΑΒΓΔ]\.\s", str(r["answers"]))[1:]):
            add(a.strip().strip('"'), "el", "human", "el-demosqa", "social-answer", "human",
                h("demosqa", str(r["id"]), str(j)), "2024")
    c = pd.read_parquet(raw / "ilsp__greek_civics_qa/data/default-00000-of-00001.parquet")
    for _, r in c.iterrows():
        g = h("civics", str(r["id"]))
        add(str(r["answer"]), "el", "human", "el-civics-textbook", "school-textbook", "human", g, "textbook")
        for j in (1, 2):
            add(str(r[f"chatGPT_answer_{j}"]), "el", "ai", "el-civics-chatgpt", "school-qa",
                f"chatgpt-{r[f'chatGPT_date_{j}']}", g, "2023")
    # Greek, AI
    rows = json.loads((raw / "el_gpt4_selfinstruct.json").read_text(encoding="utf-8"))
    k = 0
    for i in sorted(range(len(rows)), key=lambda i: h("gpt4el", str(i))):
        if k >= 1000:
            break
        k += add(rows[i].get("output"), "el", "ai", "el-gpt4-selfinstruct", "instruction", "gpt-4",
                 h("el-gpt4", str(i)), "2023")
    t = pq.read_table(raw / "el_eu_instruct.parquet", columns=["messages"]).column("messages").to_pylist()
    k = 0
    for i in sorted(range(len(t)), key=lambda i: h("euinst", str(i))):
        if k >= 1000:
            break
        reply = " ".join(m["content"] for m in t[i] if m["role"] == "assistant")
        k += add(reply, "el", "ai", "el-eu-instruct", "instruction", "unknown", h("el-eu", str(i)), "2025")
    for r in zst(raw / "agentlans__lightblue-tagengo-gpt4/Greek.jsonl.zst"):
        add(r["output"], "el", "ai", "el-tagengo-gpt4", "chat-answer", "gpt-4", h("tagengo-el", r["id"]), "2024")
    # English
    k = 0
    for r in sorted(zst(raw / "agentlans__lightblue-tagengo-gpt4/English.jsonl.zst"),
                    key=lambda r: h("tagengo-en", r["id"])):
        if k >= 1500:
            break
        k += add(r["output"], "en", "ai", "en-tagengo-gpt4", "chat-answer", "gpt-4", h("tagengo-en", r["id"]), "2024")
    a = pd.read_csv(raw / "dropslop__ai-tells-student-essays/ai_essays.csv")
    for _, r in a.iterrows():
        add(r["text"], "en", "ai", "en-dropslop-essays", "student-essay", r["model"],
            h("dropslop", r["prompt_name"], str(r["grade"]), r["model"], str(r["rep"])), "2026-12")
    p = pd.read_csv(raw / "realbenpope__PERSUADE_manageable/persuade_full_text.csv")
    k = 0
    for _, r in p.loc[sorted(p.index, key=lambda i: h("persuade", p.at[i, "essay_id_comp"]))].iterrows():
        if k >= 1500:
            break
        k += add(r["full_text"], "en", "human", "en-persuade", "student-essay", "human",
                 h("persuade", r["essay_id_comp"]), "pre-2022")
    k1 = k2 = 0
    with (raw / "hc3_all.jsonl").open(encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    for i in sorted(range(len(rows)), key=lambda i: h("hc3", str(i))):
        r = rows[i]
        g = h("hc3", r["question"])
        for t_ in (r.get("human_answers") or [])[:1]:
            if k1 < 1000:
                k1 += add(t_, "en", "human", "en-hc3", "qa-" + r["source"], "human", g, "pre-2023")
        for t_ in (r.get("chatgpt_answers") or [])[:1]:
            if k2 < 1000:
                k2 += add(t_, "en", "ai", "en-hc3", "qa-" + r["source"], "chatgpt-2023-01", g, "2023-01")
    seen_id: set[str] = set()
    seen_text: set[str] = set()
    uniq = []
    for w in out:  # duplicates (identical answers) are kept once
        if w["id"] in seen_id or w["text"] in seen_text:
            continue
        seen_id.add(w["id"])
        seen_text.add(w["text"])
        uniq.append(w)
    return uniq


# ------------------------------------------------------------------------------------------ score
def score(pool: Path, selection: Path, out: Path, observer: str, performer: str, config: dict,
          only_binoculars: bool = False) -> None:
    import pyarrow.parquet as pq
    from ag_ai_detection.lmstats import LMPairConfig, LMScorer

    cfg = LMPairConfig.from_dict(config)
    ids = set(json.loads(selection.read_text()))
    done = set()
    if out.exists():
        done = {json.loads(line)["id"] for line in out.read_text().splitlines() if line.strip()}
    rows = [r for r in pq.read_table(pool).to_pylist() if r["id"] in ids and r["id"] not in done]
    print(f"to score: {len(rows)}", flush=True)
    scorer = LMScorer(cfg, observer, performer, threads=4)
    with out.open("a", encoding="utf-8") as fo:
        for n, r in enumerate(rows):
            f = scorer.features(r["text"], only_binoculars=only_binoculars)
            fo.write(json.dumps({"id": r["id"], **(f or {"error": "too_short"})}) + "\n")
            fo.flush()
            if n % 100 == 0:
                print(n, flush=True)


# ------------------------------------------------------------------------------------------- fit
ARTIFACT_FORMAT = "aidetect-lm-1"
SCORE = "bino"
EPS = 1e-6  # the threshold sits this far above the boundary human score (score units, about 0.5-1.3)


def _load_feats(paths: list[Path]) -> dict[str, dict]:
    feats: dict[str, dict] = {}
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                feats[r["id"]] = r
    return feats


def _windows(pool: Path, lang: str, split: str, kinds: tuple[str, ...]) -> list[dict]:
    """Windows of one language and split from the sources of the given kinds (calibration_human, ...).
    Text is dropped: nothing below needs it."""
    import pyarrow.parquet as pq

    src = json.loads(CRITERIA.read_text(encoding="utf-8"))["sources"][lang]
    want = {(("human" if k.endswith("_human") else "ai"), s): k for k in kinds for s in src[k]}
    cols = ["id", "lang", "cat", "source", "generator", "group", "split", "era", "words"]
    out = []
    for r in pq.read_table(pool, columns=cols).to_pylist():
        k = want.get((r["cat"], r["source"]))
        if r["lang"] == lang and r["split"] == split and k:
            out.append({**r, "kind": k})
    return out


def _score(feats: dict[str, dict], ws: list[dict]):
    import numpy as np

    missing = [w["id"] for w in ws if w["id"] not in feats or SCORE not in feats[w["id"]]]
    if missing:
        raise SystemExit(f"{len(missing)} windows have no {SCORE} feature; score them first")
    return np.array([-feats[w["id"]][SCORE] for w in ws], dtype=float)


def sigmoid(z):
    import numpy as np

    return 1.0 / (1.0 + np.exp(-z))


def platt(s, y) -> tuple[float, float]:
    from sklearn.linear_model import LogisticRegression

    lr = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000)
    lr.fit(s.reshape(-1, 1), y)
    return float(lr.coef_[0, 0]), float(lr.intercept_[0])


def choose_score_threshold(s_h, src_h, pooled_max: float, per_source_max: float) -> tuple[float, dict]:
    """The lowest score threshold t with pooled FPR(s >= t) <= pooled_max and, for every source,
    FPR <= per_source_max. FPR(t) only drops just above a human score, so the candidates are the human
    scores (+EPS) and the lowest human score itself."""
    import numpy as np

    srcs = sorted(set(src_h))
    masks = {s: np.array([x == s for x in src_h]) for s in srcs}
    cands = np.concatenate([[s_h.min()], np.unique(s_h) + EPS])
    for t in np.sort(cands):
        flag = s_h >= t
        per = {s: float(flag[m].mean()) for s, m in masks.items()}
        if flag.mean() <= pooled_max and all(v <= per_source_max for v in per.values()):
            return float(t), {"pooled": float(flag.mean()), "per_source": per}
    raise SystemExit("no threshold satisfies the rule")  # unreachable: above the maximum nothing is flagged


def sha256_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            d.update(b)
    return d.hexdigest()


def fit(pool: Path, feat_paths: list[Path], config: dict, models_dir: Path, out_dir: Path, report: Path,
        version: str) -> None:
    import platform

    import numpy as np
    import sklearn

    crit = json.loads(CRITERIA.read_text(encoding="utf-8"))
    rule = crit["operating_point"]
    feats = _load_feats(feat_paths)
    files = {}
    for role in ("observer", "performer"):
        d = models_dir / config[role].replace("/", "__")
        files[role] = {p.name: sha256_file(p) for p in sorted(d.iterdir()) if p.is_file()}
    record = {"criteria": crit["id"], "artifact_format": ARTIFACT_FORMAT, "score": f"-{SCORE}",
              "threshold_rule": rule["ai_threshold_rule"], "low_threshold_rule": rule["low_threshold_rule"],
              "data": "DEV windows of the calibration sources only (held-out sources and every TEST window unread)",
              "python": platform.python_version(), "numpy": np.__version__, "sklearn": sklearn.__version__,
              "languages": {}}
    for lang in ("el", "en"):
        ws = _windows(pool, lang, "dev", ("calibration_human", "calibration_ai"))
        s = _score(feats, ws)
        y = np.array([0 if w["cat"] == "human" else 1 for w in ws])
        hm = y == 0
        src_h = [w["source"] for w, m in zip(ws, hm, strict=True) if m]
        t, dev_fpr = choose_score_threshold(s[hm], src_h, 0.005, 0.01)
        a, b = platt(s, y)
        if a <= 0:
            raise SystemExit(f"{lang}: Platt slope {a} is not positive")
        p = sigmoid(a * s + b)
        p_ai = float(sigmoid(a * t + b))
        p_low = min(0.2, p_ai)
        in_gap = int(((s > t - EPS) & (s < t)).sum())
        recall = {}
        for src in sorted({w["source"] for w in ws if w["cat"] == "ai"}):
            m = np.array([w["source"] == src and w["cat"] == "ai" for w in ws])
            recall[src] = {"n": int(m.sum()), "recall": float((p[m] >= p_ai).mean())}
        doc = {"format": ARTIFACT_FORMAT, "name": f"aidetect-lm-{lang}", "version": version, "family": "aidetect-2",
               "languages": [lang], "task": "ai_writing_detection", "criteria": crit["id"],
               "lm_pair": {**config, "files_sha256": files},
               "score": {"feature": SCORE, "sign": -1, "description": "s = -bino; higher is more AI-like"},
               "window": {"min_words": 100, "max_words": 300,
                          "rule": "first window per document (ml/pipeline/aidetect2.py)"},
               "calibration": {"method": "platt", "a": a, "b": b, "fitted_on": "dev calibration windows"},
               "thresholds": {"ai": p_ai, "low": p_low, "ai_score": t}}
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"aidetect-lm-{lang}-{version}.json"
        path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        record["languages"][lang] = {
            "artifact": path.name, "artifact_sha256": sha256_file(path),
            "dev_windows": {"human": int(hm.sum()), "ai": int((~hm).sum())},
            "dev_windows_per_source": {f"{w_src}/{c}": n for (w_src, c), n in sorted(
                _count((w["source"], w["cat"]) for w in ws).items())},
            "platt": {"a": a, "b": b}, "thresholds": doc["thresholds"],
            "dev_human_fpr_at_threshold": dev_fpr, "dev_ai_recall_at_threshold": recall,
            "dev_windows_within_eps_below_threshold": in_gap,
        }
        print(lang, json.dumps(record["languages"][lang], indent=1))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _count(it) -> dict:
    c: dict = {}
    for k in it:
        c[k] = c.get(k, 0) + 1
    return c


# -------------------------------------------------------------------------------------- evaluate
def _label(p: float, th: dict) -> str:
    return "ai_consistent" if p >= th["ai"] else ("inconclusive" if p >= th["low"] else "not_flagged")


def _rate(k: int, n: int) -> dict:
    from ml.pipeline.metrics import wilson

    lo, hi = wilson(k, n)
    return {"n": n, "k": k, "rate": round(k / n, 4) if n else None,
            "wilson95": [None if lo is None else round(lo, 4), None if hi is None else round(hi, 4)]}


def evaluate_language(ws: list[dict], s, art: dict, crit: dict, ngram: dict | None) -> dict:  # noqa: C901
    import numpy as np

    from ml.pipeline.metrics import ece, reliability, roc_auc

    req = crit["requirements_per_language"]
    th = art["thresholds"]
    a, b = art["calibration"]["a"], art["calibration"]["b"]
    p = sigmoid(a * s + b)
    y = np.array([0 if w["cat"] == "human" else 1 for w in ws])
    flag = p >= th["ai"]
    lab = [_label(float(x), th) for x in p]
    hum, ai = y == 0, y == 1
    cal = np.array([w["kind"].startswith("calibration") for w in ws])
    out: dict = {"n_windows": {"human": int(hum.sum()), "ai": int(ai.sum())}, "thresholds": th}

    by_src: dict = {}
    for (src, cat), _ in sorted(_count((w["source"], w["cat"]) for w in ws).items()):
        m = np.array([w["source"] == src and w["cat"] == cat for w in ws])
        kind = ws[int(np.argmax(m))]["kind"]
        labels = _count(lab[i] for i in np.flatnonzero(m))
        key = "false_positive" if cat == "human" else "recall"
        by_src[f"{src}/{cat}"] = {"kind": kind, key: _rate(int(flag[m].sum()), int(m.sum())), "labels": labels,
                                  "mean_p": round(float(p[m].mean()), 4)}
    out["per_source"] = by_src
    gens: dict = {}
    for g in sorted({w["generator"] for w in ws if w["cat"] == "ai"}):
        m = np.array([w["cat"] == "ai" and w["generator"] == g for w in ws])
        gens[g] = _rate(int(flag[m].sum()), int(m.sum()))
    out["recall_per_generator"] = gens
    eras: dict = {}
    for src, era in sorted({(w["source"], w["era"]) for w in ws if w["cat"] == "human"}):
        m = np.array([w["cat"] == "human" and w["source"] == src and w["era"] == era for w in ws])
        eras[f"{src}/{era}"] = _rate(int(flag[m].sum()), int(m.sum()))
    out["false_positive_per_human_source_era"] = eras
    lengths: dict = {}
    for lo, hi in ((100, 149), (150, 199), (200, 300)):
        ml = np.array([lo <= w["words"] <= hi for w in ws])
        lengths[f"{lo}-{hi}"] = {"false_positive": _rate(int((flag & ml & hum).sum()), int((ml & hum).sum())),
                                 "recall": _rate(int((flag & ml & ai).sum()), int((ml & ai).sum()))}
    out["by_length"] = lengths

    # same-prompt pairs: a textbook answer and the ChatGPT answers to the same question (same group)
    by_group: dict = {}
    for i, w in enumerate(ws):
        if w["source"] in ("el-civics-textbook", "el-civics-chatgpt"):
            by_group.setdefault(w["group"], {"h": [], "a": []})["h" if w["cat"] == "human" else "a"].append(i)
    pairs = [(hi_, ai_) for g in by_group.values() for hi_ in g["h"] for ai_ in g["a"]]
    if pairs:
        out["same_prompt_pairs"] = {
            "n_pairs": len(pairs), "n_questions": sum(1 for g in by_group.values() if g["h"] and g["a"]),
            "ai_answer_scored_higher": round(float(np.mean([p[j] > p[i] for i, j in pairs])), 4),
            "human_not_flagged_and_ai_flagged": int(sum(1 for i, j in pairs if not flag[i] and flag[j])),
            "both_flagged": int(sum(1 for i, j in pairs if flag[i] and flag[j])),
            "neither_flagged": int(sum(1 for i, j in pairs if not flag[i] and not flag[j])),
            "human_flagged_ai_not": int(sum(1 for i, j in pairs if flag[i] and not flag[j])),
        }

    # pseudo-documents: test human windows of one source, ordered by window id, in documents of 3 windows;
    # windows are scored independently, so a document is flagged if any of its windows is ai_consistent
    docs_fp = docs_n = 0
    per_doc_src: dict = {}
    for src in sorted({w["source"] for w in ws if w["cat"] == "human"}):
        idx = sorted((i for i, w in enumerate(ws) if w["cat"] == "human" and w["source"] == src),
                     key=lambda i: ws[i]["id"])
        chunks = [idx[k:k + 3] for k in range(0, len(idx) - len(idx) % 3, 3)]
        fp = sum(1 for c in chunks if any(flag[i] for i in c))
        per_doc_src[src] = _rate(fp, len(chunks))
        docs_fp, docs_n = docs_fp + fp, docs_n + len(chunks)
    out["pseudo_documents"] = {"pooled": _rate(docs_fp, docs_n), "per_source": per_doc_src}

    calm = cal
    out["calibration_sources"] = {
        "false_positive": _rate(int((flag & hum & calm).sum()), int((hum & calm).sum())),
        "recall": _rate(int((flag & ai & calm).sum()), int((ai & calm).sum())),
        "ece_10": round(float(ece(y[calm], p[calm])), 4), "reliability": reliability(y[calm], p[calm])}
    out["held_out_sources"] = {
        "false_positive": _rate(int((flag & hum & ~calm).sum()), int((hum & ~calm).sum())),
        "recall": _rate(int((flag & ai & ~calm).sum()), int((ai & ~calm).sum())),
        "roc_auc": round(float(roc_auc(y[~calm], p[~calm]) or float("nan")), 4)}
    out["all_sources"] = {"false_positive": _rate(int((flag & hum).sum()), int(hum.sum())),
                          "recall": _rate(int((flag & ai).sum()), int(ai.sum())),
                          "roc_auc": round(float(roc_auc(y, p)), 4), "ece_10": round(float(ece(y, p)), 4),
                          "labels_human": _count(lab[i] for i in np.flatnonzero(hum)),
                          "labels_ai": _count(lab[i] for i in np.flatnonzero(ai))}

    per_src_ok = {k: v["false_positive"]["rate"] <= req["every_human_source_test"]["false_positive_rate_max"]
                  for k, v in by_src.items() if k.endswith("/human") and v["false_positive"]["n"] >= 100}
    cs = out["calibration_sources"]
    checks = {
        "min_human_test_windows": int(hum.sum()) >= req["min_human_test_windows"],
        "min_ai_test_windows": int(ai.sum()) >= req["min_ai_test_windows"],
        "calibration_sources_pooled_fpr": cs["false_positive"]["rate"]
        <= req["calibration_sources_test"]["pooled_human_false_positive_rate_max"],
        "calibration_sources_pooled_fpr_wilson95_upper": cs["false_positive"]["wilson95"][1]
        <= req["calibration_sources_test"]["pooled_human_false_positive_rate_wilson95_upper_max"],
        "calibration_sources_ece": cs["ece_10"] <= req["calibration_sources_test"]["expected_calibration_error_max"],
        "every_human_source_fpr": all(per_src_ok.values()),
        "all_human_pooled_fpr": out["all_sources"]["false_positive"]["rate"]
        <= req["all_human_test_pooled_false_positive_rate_max"],
        "all_sources_roc_auc": out["all_sources"]["roc_auc"] >= req["all_sources_roc_auc_min"],
        "all_ai_recall": out["all_sources"]["recall"]["rate"] >= req["all_ai_test_recall_at_operating_point_min"],
        "pseudo_document_fpr": out["pseudo_documents"]["pooled"]["rate"]
        <= req["pseudo_document_test"]["document_false_positive_rate_max"],
    }
    out["every_human_source_fpr_detail"] = per_src_ok
    out["checks"] = checks
    out["passed"] = all(checks.values())

    if ngram is not None:  # the n-gram model aidetect-en 1.0.0 on the same windows, at its own threshold
        q = np.array([ngram[w["id"]] for w in ws])
        nflag = q >= ngram["__ai__"]
        cmp_: dict = {}
        for (src, cat), _ in sorted(_count((w["source"], w["cat"]) for w in ws).items()):
            m = np.array([w["source"] == src and w["cat"] == cat for w in ws])
            cmp_[f"{src}/{cat}"] = {"aidetect_lm": _rate(int(flag[m].sum()), int(m.sum())),
                                    "aidetect_en_1_0_0": _rate(int(nflag[m].sum()), int(m.sum()))}
        out["comparison_aidetect_en_1_0_0"] = {
            "threshold": ngram["__ai__"], "per_source": cmp_, "roc_auc": round(float(roc_auc(y, q)), 4),
            "all_human_false_positive": _rate(int((nflag & hum).sum()), int(hum.sum())),
            "all_ai_recall": _rate(int((nflag & ai).sum()), int(ai.sum()))}
    return out


def evaluate(pool: Path, feat_paths: list[Path], artifacts: list[Path], report: Path,
             ngram_artifact: Path | None) -> None:
    crit = json.loads(CRITERIA.read_text(encoding="utf-8"))
    feats = _load_feats(feat_paths)
    rec: dict = {"criteria": crit["id"], "split": "test", "languages": {}}
    for path in artifacts:
        art = json.loads(path.read_text(encoding="utf-8"))
        if art.get("format") != ARTIFACT_FORMAT:
            raise SystemExit(f"{path}: not an {ARTIFACT_FORMAT} artefact")
        (lang,) = art["languages"]
        ws = _windows(pool, lang, "test", ("calibration_human", "calibration_ai", "held_out_human", "held_out_ai"))
        s = _score(feats, ws)
        ngram = None
        if ngram_artifact is not None and lang == "en":
            ngram = _ngram_scores(pool, ngram_artifact, {w["id"] for w in ws})
        res = evaluate_language(ws, s, art, crit, ngram)
        rec["languages"][lang] = {"artifact": path.name, "artifact_sha256": sha256_file(path), **res}
        print(lang, "passed" if res["passed"] else "FAILED", json.dumps(res["checks"]))
    if ngram_artifact is not None:
        rec["ngram_artifact_sha256"] = sha256_file(ngram_artifact)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _ngram_scores(pool: Path, artifact: Path, ids: set[str]) -> dict:
    import pyarrow.parquet as pq
    from ag_ai_detection.model import load_artifact

    m = load_artifact(artifact)
    out: dict = {"__ai__": m.thresholds.ai}
    for r in pq.read_table(pool, columns=["id", "text"]).to_pylist():
        if r["id"] in ids:
            out[r["id"]] = m.predict_text(r["text"])[1]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pool")
    p.add_argument("raw", type=Path)
    p.add_argument("out", type=Path)
    s = sub.add_parser("score")
    s.add_argument("pool", type=Path)
    s.add_argument("selection", type=Path)
    s.add_argument("out", type=Path)
    s.add_argument("--observer", required=True)
    s.add_argument("--performer", required=True)
    s.add_argument("--config", type=Path, required=True, help="JSON with the LMPairConfig (repos, revisions)")
    s.add_argument("--only-binoculars", action="store_true")
    f = sub.add_parser("fit")
    f.add_argument("pool", type=Path)
    f.add_argument("feats", type=Path, nargs="+")
    f.add_argument("--config", type=Path, required=True)
    f.add_argument("--models-dir", type=Path, required=True, help="local copies of the two models (for sha256)")
    f.add_argument("--out-dir", type=Path, required=True)
    f.add_argument("--report", type=Path, required=True)
    f.add_argument("--version", default="2.0.0")
    e = sub.add_parser("evaluate")
    e.add_argument("pool", type=Path)
    e.add_argument("feats", type=Path, nargs="+")
    e.add_argument("--artifact", type=Path, action="append", required=True)
    e.add_argument("--report", type=Path, required=True)
    e.add_argument("--ngram-artifact", type=Path, help="aidetect-en 1.0.0, for the comparison")
    ns = ap.parse_args()
    if ns.cmd == "pool":
        import pyarrow as pa
        import pyarrow.parquet as pq

        rows = build_pool(ns.raw)
        pq.write_table(pa.Table.from_pylist(rows), ns.out)
        counts: dict = {}
        for r in rows:
            k = (r["lang"], r["cat"], r["source"], r["split"])
            counts[k] = counts.get(k, 0) + 1
        for k in sorted(counts):
            print(*k, counts[k])
    elif ns.cmd == "score":
        score(ns.pool, ns.selection, ns.out, ns.observer, ns.performer, json.loads(ns.config.read_text()),
              ns.only_binoculars)
    elif ns.cmd == "fit":
        fit(ns.pool, ns.feats, json.loads(ns.config.read_text()), ns.models_dir, ns.out_dir, ns.report, ns.version)
    elif ns.cmd == "evaluate":
        evaluate(ns.pool, ns.feats, ns.artifact, ns.report, ns.ngram_artifact)


if __name__ == "__main__":
    main()
