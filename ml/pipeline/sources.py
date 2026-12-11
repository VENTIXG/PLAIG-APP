"""Dataset loaders (one per manifest) and download/verification.

Every loader yields plain records with EXPLICIT labels taken from the dataset's documented
fields; nothing is inferred from detector output. Categories are kept separate:

* ``human``                      — written by people (per the dataset's documentation)
* ``ai_generated``               — produced by a language model
* ``ai_paraphrased``             — model output rewritten by a model
* ``human_text_ai_paraphrased``  — human text rewritten by a model

Only ``human`` and ``ai_generated`` are used to TRAIN the binary classifier. The other categories
are evaluation-only and are always reported separately.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

MANIFEST_DIR = Path(__file__).resolve().parents[1] / "datasets" / "manifests"
csv.field_size_limit(sys.maxsize)


@dataclass
class Record:
    rid: str
    text: str
    category: str
    language: str
    dataset: str
    domain: str
    generator: str
    group: str
    split: str  # train | validation | test | eval_only

    @property
    def label(self) -> int:
        """Binary training label: 1 = AI-generated class, 0 = human. Raises for other categories."""
        if self.category == "human":
            return 0
        if self.category == "ai_generated":
            return 1
        raise ValueError(f"category {self.category} is evaluation-only")


def load_manifest(dataset_id: str) -> dict:
    return json.loads((MANIFEST_DIR / f"{dataset_id}.json").read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(dataset_id: str, data_dir: Path) -> list[Path]:
    """Download the manifest's files at the pinned revision and verify their sha256."""
    m = load_manifest(dataset_id)
    repo = m["source"].split("huggingface.co/datasets/")[1]
    out = []
    for f in m["files"]:
        dest = data_dir / f["local"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            url = f"https://huggingface.co/datasets/{repo}/resolve/{m['revision']}/{f['path']}"
            tmp = dest.with_suffix(dest.suffix + ".part")
            urllib.request.urlretrieve(url, tmp)  # noqa: S310 - fixed https host
            tmp.rename(dest)
        got = sha256_file(dest)
        if got != f["sha256"]:
            raise ValueError(f"{dest.name}: sha256 {got} does not match the manifest")
        out.append(dest)
    return out


def verify(dataset_id: str, data_dir: Path) -> None:
    for f in load_manifest(dataset_id)["files"]:
        got = sha256_file(data_dir / f["local"])
        if got != f["sha256"]:
            raise ValueError(f"{f['local']}: sha256 mismatch")


def _h(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _group_split(group: str) -> str:
    b = int(group[:8], 16) % 100
    return "train" if b < 70 else "validation" if b < 85 else "test"


def load_hc3(data_dir: Path) -> Iterator[Record]:
    with (data_dir / "hc3_all.jsonl").open(encoding="utf-8") as fh:
        for i, line in enumerate(fh):
            row = json.loads(line)
            group = _h("hc3", row["question"])
            split = _group_split(group)
            for j, t in enumerate(row.get("human_answers") or []):
                yield Record(_h("hc3", str(i), "h", str(j)), t, "human", "en", "hc3-en", row["source"],
                             "human", group, split)
            for j, t in enumerate(row.get("chatgpt_answers") or []):
                yield Record(_h("hc3", str(i), "a", str(j)), t, "ai_generated", "en", "hc3-en", row["source"],
                             "chatgpt-2023-01", group, split)


def _mage_category(src: str, label: str) -> tuple[str, str, str]:
    """(category, domain, generator) from MAGE's src field; asserts consistency with its label."""
    domain = src.split("_")[0]
    if src.endswith("_human_para"):
        return "human_text_ai_paraphrased", domain, "paraphraser(see MAGE paper)"
    if src.endswith("_gpt4_para"):
        return "ai_paraphrased", domain, "gpt-4+paraphraser"
    if src.endswith("_human"):
        if label != "1":
            raise ValueError(f"MAGE label/src mismatch: {src} has label {label}")
        return "human", domain, "human"
    if src.endswith("_gpt4"):
        return "ai_generated", domain, "gpt-4"
    if "_machine_" in src:
        if label != "0":
            raise ValueError(f"MAGE label/src mismatch: {src} has label {label}")
        rest = src.split("_machine_", 1)[1]
        method, _, model = rest.partition("_")
        return "ai_generated", domain, f"{model}({method})"
    raise ValueError(f"unknown MAGE src {src}")


def load_mage(data_dir: Path) -> Iterator[Record]:
    for local, split in (("mage_train.csv", "train"), ("mage_valid.csv", "validation"), ("mage_test.csv", "test"),
                         ("mage_ood_gpt.csv", "eval_only"), ("mage_ood_gpt_para.csv", "eval_only")):
        with (data_dir / local).open(encoding="utf-8-sig", newline="") as fh:
            for i, row in enumerate(csv.DictReader(fh)):
                cat, domain, gen = _mage_category(row["src"], row["label"])
                tag = "ood_" + domain if split == "eval_only" else domain
                yield Record(_h("mage", local, str(i)), row["text"], cat, "en", "mage-en", tag, gen,
                             _h("mage", local, str(i)), split)


def load_greek(data_dir: Path) -> Iterator[Record]:
    import pyarrow.parquet as pq

    t = pq.read_table(data_dir / "el_legal_test.parquet", columns=["text"])
    for i, txt in enumerate(t.column("text").to_pylist()):
        yield Record(_h("el-legal", str(i)), txt, "human", "el", "el-legal-human", "legal", "human",
                     _h("el-legal", str(i)), "eval_only")
    t = pq.read_table(data_dir / "el_wikipedia_20231101_shard2.parquet", columns=["id", "text"])
    for wid, txt in zip(t.column("id").to_pylist(), t.column("text").to_pylist(), strict=True):
        yield Record(_h("el-wiki", wid), txt, "human", "el", "el-wikipedia-human", "encyclopedia", "human",
                     _h("el-wiki", wid), "eval_only")
    for i, row in enumerate(json.loads((data_dir / "el_gpt4_selfinstruct.json").read_text(encoding="utf-8"))):
        yield Record(_h("el-gpt4", str(i)), row.get("output") or "", "ai_generated", "el", "el-gpt4-selfinstruct",
                     "instruction", "gpt-4", _h("el-gpt4", str(i)), "eval_only")
    t = pq.read_table(data_dir / "el_eu_instruct.parquet", columns=["messages"])
    for i, msgs in enumerate(t.column("messages").to_pylist()):
        reply = " ".join(m["content"] for m in msgs if m["role"] == "assistant")
        yield Record(_h("el-eu", str(i)), reply, "ai_generated", "el", "el-eu-instruct", "instruction",
                     "unknown(synthgen-if)", _h("el-eu", str(i)), "eval_only")


LOADERS = {"hc3-en": load_hc3, "mage-en": load_mage}
GREEK_DATASETS = ("el-legal-human", "el-wikipedia-human", "el-gpt4-selfinstruct", "el-eu-instruct")


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Download (pinned revision) and verify every dataset manifest's files.")
    ap.add_argument("--data-dir", type=Path, required=True)
    ns = ap.parse_args()
    ns.data_dir.mkdir(parents=True, exist_ok=True)
    for manifest in sorted(MANIFEST_DIR.glob("*.json")):
        for p in fetch(manifest.stem, ns.data_dir):
            print(f"ok {p.name}")
