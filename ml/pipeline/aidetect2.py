"""The ``aidetect-2`` pipeline: windows, token statistics, fitting and held-out evaluation.

Subcommands:

* ``pool DATA_DIR OUT.parquet``: builds one window (100-300 words) per source document from the files
  of the dataset manifests, with ``split`` = dev/test by hash of the document group. The rules are in
  ml/evaluation/criteria-aidetect-2.json. Text stays in the local parquet file and is never committed.
* ``score POOL SELECTION.json OUT.jsonl --observer DIR --performer DIR``: computes the ``lmstats-1``
  token statistics of the selected windows with the application's own code
  (``ag_ai_detection.lmstats``). Resumable.
* ``fit``: fits the detector on DEV windows of the calibration sources only. It then applies Platt
  calibration and the pre-registered threshold rule, and writes the artefact.
* ``evaluate``: scores TEST windows against the pre-registered criteria and writes the report
  (counts and metrics only, never text).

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
import sys
from pathlib import Path

CRITERIA = Path(__file__).resolve().parents[1] / "evaluation" / "criteria-aidetect-2.json"
WORD = re.compile(r"\S+")
csv.field_size_limit(sys.maxsize)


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
def score(pool: Path, selection: Path, out: Path, observer: str, performer: str, config: dict) -> None:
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
            f = scorer.features(r["text"])
            fo.write(json.dumps({"id": r["id"], **(f or {"error": "too_short"})}) + "\n")
            fo.flush()
            if n % 100 == 0:
                print(n, flush=True)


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
        score(ns.pool, ns.selection, ns.out, ns.observer, ns.performer, json.loads(ns.config.read_text()))


if __name__ == "__main__":
    main()
