"""Dataset validation, de-duplication, leakage control and windowing.

Steps (each counted in the report; the report contains counts only, never text):
1. load records from the manifest loaders (sha256 of every file verified first);
2. drop empty texts and texts whose identified language differs from the manifest language;
3. exact de-duplication on the canonical text (features.canonical_text): within a split the first
   occurrence is kept; ACROSS splits the copy in the later split is dropped, precedence
   train > validation > test > eval_only, so no evaluation text also occurs in training;
4. per-split caps (deterministic: records ordered by their id hash) to bound training cost while
   keeping every (domain, category) cell balanced;
5. windowing with the application's own window builder (windows.py); windows shorter than
   MIN_TRAIN_WORDS are dropped. All windows of one record inherit its split and group.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from ag_ai_detection.features import canonical_text
from ag_ai_detection.windows import WindowConfig, build_windows, units_from_text
from ag_language import identify_language

from . import sources

MIN_TRAIN_WORDS = 50
SPLIT_ORDER = {"train": 0, "validation": 1, "test": 2, "eval_only": 3}
CAPS = {  # max records per (dataset, split, domain, category)
    "en": {"train": 4000, "validation": 800, "test": None, "eval_only": None},
    "el": {"eval_only": 3000},
}
MAX_WINDOWS_PER_RECORD = {"en": 3, "el": 2}


def _lang_ok(text: str, lang: str) -> bool:
    return identify_language(text[:4000]).language == lang


def prepare(language: str, data_dir: Path, out_dir: Path, report_path: Path) -> dict:
    datasets = ["hc3-en", "mage-en"] if language == "en" else list(sources.GREEK_DATASETS)
    for d in datasets:
        sources.verify(d, data_dir)
    loaders = ([sources.load_hc3, sources.load_mage] if language == "en" else [sources.load_greek])
    report: dict = {"language": language, "datasets": {d: sources.load_manifest(d)["revision"] for d in datasets},
                    "dropped": Counter(), "records_in": Counter()}
    records = []
    for load in loaders:
        for r in load(data_dir):
            report["records_in"][f"{r.dataset}/{r.split}/{r.category}"] += 1
            if not r.text or not r.text.strip():
                report["dropped"]["empty"] += 1
                continue
            records.append(r)
    records.sort(key=lambda r: (SPLIT_ORDER[r.split], r.rid))
    seen: dict[str, str] = {}
    kept = []
    for r in records:
        h = hashlib.sha256(canonical_text(r.text).encode("utf-8")).hexdigest()
        if h in seen:
            report["dropped"]["duplicate_same_split" if seen[h] == r.split else "duplicate_cross_split_leakage"] += 1
            continue
        seen[h] = r.split
        kept.append(r)
    cells: dict[tuple, list] = defaultdict(list)
    for r in kept:
        cells[(r.dataset, r.split, r.domain, r.category)].append(r)
    sampled = []
    caps = CAPS[language]
    for key, rs in sorted(cells.items()):
        cap = caps.get(key[1])
        if cap is not None and len(rs) > cap:
            report["dropped"]["sampling_cap"] += len(rs) - cap
            rs = rs[:cap]
        sampled.extend(rs)
    wcfg = WindowConfig()
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {s: (out_dir / f"{s}.jsonl").open("w", encoding="utf-8") for s in SPLIT_ORDER}
    windows_out: Counter = Counter()
    try:
        for r in sampled:
            if not _lang_ok(r.text, language):
                report["dropped"]["language_mismatch"] += 1
                continue
            units = units_from_text(r.text, language)
            wins = [w for w in build_windows(units, wcfg) if w.words >= MIN_TRAIN_WORDS]
            if not wins:
                report["dropped"]["no_window_of_min_length"] += 1
                continue
            for w in wins[:MAX_WINDOWS_PER_RECORD[language]]:
                files[r.split].write(json.dumps({
                    "wid": f"{r.rid}:{w.seq}", "rid": r.rid, "text": r.text[w.start:w.end], "words": w.words,
                    "category": r.category, "language": language, "dataset": r.dataset, "domain": r.domain,
                    "generator": r.generator, "group": r.group, "split": r.split}, ensure_ascii=False) + "\n")
                windows_out[f"{r.dataset}/{r.split}/{r.category}"] += 1
    finally:
        for fh in files.values():
            fh.close()
    report["windows_out"] = windows_out
    report["min_train_words"] = MIN_TRAIN_WORDS
    report["window_config"] = wcfg.to_dict()
    report["caps"] = caps
    report = json.loads(json.dumps(report, sort_keys=True))
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--language", choices=["en", "el"], required=True)
    ap.add_argument("--data-dir", type=Path, required=True, help="directory with the downloaded raw files")
    ap.add_argument("--out-dir", type=Path, required=True, help="where prepared windows are written (not committed)")
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()
    rep = prepare(a.language, a.data_dir, a.out_dir, a.report)
    print(json.dumps({"dropped": rep["dropped"], "windows_out": rep["windows_out"]}, indent=1))


if __name__ == "__main__":
    main()
