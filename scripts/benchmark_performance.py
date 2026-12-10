#!/usr/bin/env python3
"""Performance benchmark (Phase 5, §19). Run through scripts/benchmark.sh, which starts a real API server
and Celery worker against a throw-away ``*_bench`` database.

Measured, never estimated:
* upload latency (HTTP), document-processing stages, similarity stages (from analysis_job_stages),
  export latency, per document size (300 ... 30 000 words), each copying ~20 % from indexed sources;
* repository indexing throughput for a large synthetic repository;
* concurrent documents and an assignment batch;
* AI inference cold/warm timing of the Phase 3 English artefact (NOT validated: timing only), if present;
* worker CPU time and peak resident memory (sampled from /proc), database table sizes.

Documents are synthetic: random sentences over a vocabulary taken from this repository's own English
documentation (real words, meaningless sentences). They measure cost, not quality."""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import psycopg

ROOT = Path(__file__).resolve().parents[1]
SIZES = (300, 1000, 2500, 5000, 10_000, 30_000)


# ----------------------------------------------------------------------------- synthetic text

def vocabulary() -> list[str]:
    words: set[str] = set()
    for p in sorted((ROOT / "docs").glob("*.md")):
        words.update(w.lower() for w in re.findall(r"\b[A-Za-z]{3,12}\b", p.read_text(encoding="utf-8")))
    return sorted(words)


class Gen:
    def __init__(self, seed: int):
        self.r = random.Random(seed)  # noqa: S311 - deterministic synthetic text, not security
        self.v = vocabulary()

    def sentence(self) -> str:
        n = self.r.randint(9, 18)
        ws = [self.r.choice(self.v) for _ in range(n)]
        return ws[0].capitalize() + " " + " ".join(ws[1:]) + "."

    def text(self, n_words: int) -> str:
        out, count = [], 0
        while count < n_words:
            s = self.sentence()
            out.append(s)
            count += len(s.split())
        return " ".join(out)


# ----------------------------------------------------------------------------- process sampling

def worker_pids() -> list[int]:
    pids = []
    for d in Path("/proc").iterdir():
        if d.name.isdigit():
            try:
                cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ")
            except OSError:
                continue
            if b"celery" in cmd and b"worker" in cmd and b"ag_worker" in cmd:
                pids.append(int(d.name))
    return pids


def cpu_seconds(pids: list[int]) -> float:
    tick = os.sysconf("SC_CLK_TCK")
    total = 0.0
    for p in pids:
        try:
            f = Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()
            total += (int(f[11]) + int(f[12])) / tick
        except (OSError, IndexError):
            pass
    return total


def rss_mb(pids: list[int]) -> float:
    total = 0
    for p in pids:
        try:
            for line in Path(f"/proc/{p}/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    total += int(line.split()[1])
        except OSError:
            pass
    return total / 1024


class Sampler:
    """Peak summed RSS and CPU seconds of the Celery worker processes during a block."""

    def __enter__(self):
        self.pids = worker_pids()
        self.cpu0 = cpu_seconds(self.pids)
        self.t0 = time.perf_counter()
        self.peak = rss_mb(self.pids)
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()
        return self

    def _run(self):
        while not self._stop.wait(0.05):
            self.peak = max(self.peak, rss_mb(worker_pids()))

    def __exit__(self, *exc):
        self._stop.set()
        self._th.join()
        self.wall = time.perf_counter() - self.t0
        self.cpu = cpu_seconds(worker_pids()) - self.cpu0
        return False

    def result(self) -> dict:
        return {"wall_s": round(self.wall, 3), "worker_cpu_s": round(self.cpu, 2),
                "worker_cpu_utilisation_of_one_core": round(self.cpu / self.wall, 2) if self.wall else None,
                "worker_peak_rss_mb": round(self.peak, 1)}


# ----------------------------------------------------------------------------- API helpers

class Api:
    def __init__(self, base: str, email: str, password: str):
        self.c = httpx.Client(base_url=base.rstrip("/") + "/api/v1", timeout=300)
        r = self.c.post("/auth/login", json={"email": email, "password": password})
        r.raise_for_status()
        for ck in list(self.c.cookies.jar):  # Secure cookies over plain-HTTP localhost (see acceptance_test.py)
            self.c.cookies.jar.clear(ck.domain, ck.path, ck.name)
            self.c.cookies.set(ck.name, ck.value)
        self.h = {"x-csrf-token": self.c.cookies.get("ag_csrf")}

    def get(self, p, **kw):
        r = self.c.get(p, **kw)
        r.raise_for_status()
        return r

    def post(self, p, **kw):
        r = self.c.post(p, headers=self.h, **kw)
        r.raise_for_status()
        return r

    def put(self, p, **kw):
        r = self.c.put(p, headers=self.h, **kw)
        r.raise_for_status()
        return r


def wait(api: Api, path: str, timeout=1800) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        j = api.get(path).json()
        if j.get("status") in ("COMPLETED", "PARTIAL", "FAILED", "CANCELLED"):
            return j
        time.sleep(0.2)
    raise TimeoutError(path)


def stage_times(db, job_id: str) -> dict:
    rows = db.execute("select stage, extract(epoch from finished_at - started_at) from analysis_job_stages "
                      "where job_id = %s and finished_at is not null order by attempt, seq", (job_id,)).fetchall()
    return {s: round(float(d), 3) for s, d in rows}


def upload(api: Api, name: str, text: str, **fields) -> tuple[dict, float]:
    t0 = time.perf_counter()
    d = api.post("/documents/upload", files={"file": (name, text.encode("utf-8"), "text/plain")},
                 data={k: str(v) for k, v in fields.items()}).json()
    return d, time.perf_counter() - t0


def similarity(api: Api, doc_id: str, repo: str) -> tuple[dict, str]:
    r = api.post(f"/documents/{doc_id}/similarity", json={"repository_ids": [repo]}).json()
    if r.get("job_id"):
        wait(api, f"/jobs/{r['job_id']}")
    return api.get(f"/similarity/runs/{r['id']}").json(), r.get("job_id")


# ----------------------------------------------------------------------------- benchmark

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--state", type=Path, required=True, help="JSON written by the seed step (users, institution)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sources", type=int, default=400)
    ap.add_argument("--source-words", type=int, default=2500)
    ap.add_argument("--concurrent", type=int, default=8)
    ap.add_argument("--batch", type=int, default=20)
    a = ap.parse_args()
    st = json.loads(a.state.read_text())
    db = psycopg.connect(os.environ["AG_DATABASE_URL"].replace("postgresql+psycopg", "postgresql"), autocommit=True)
    admin = Api(a.base, st["admin"], st["password"])
    teacher = admin  # the institution admin also acts as teacher (same code paths for uploads and analyses)
    gen = Gen(20261210)
    out: dict = {"host": {"cpus": os.cpu_count(), "mem_total_gb": round(os.sysconf("SC_PAGE_SIZE") * os.sysconf(
        "SC_PHYS_PAGES") / 2**30, 1), "worker_concurrency": int(os.environ.get("BENCH_WORKER_CONCURRENCY", "2"))},
        "params": vars(a) | {"state": None, "out": None}}

    # 1. large repository: sources uploaded concurrently, indexed by the worker
    repo = admin.post("/repositories", json={"name": "bench", "repository_type": "institution_owned",
                                             "scope": "institution", "passage_visibility": "full"}).json()["id"]
    source_texts = [gen.text(a.source_words) for _ in range(a.sources)]
    with Sampler() as smp:
        t0 = time.perf_counter()
        with ThreadPoolExecutor(8) as ex:
            ups = list(ex.map(lambda i: admin.post(f"/repositories/{repo}/sources", files={
                "file": (f"s{i}.txt", source_texts[i].encode(), "text/plain")}).json(), range(a.sources)))
        upload_s = time.perf_counter() - t0
        while True:
            n = db.execute("select count(*) from source_versions sv join sources s on s.id = sv.source_id "
                           "where s.repository_id = %s and sv.indexing_status = 'indexed'", (repo,)).fetchone()[0]
            if n >= a.sources:
                break
            time.sleep(0.5)
    words = sum(len(t.split()) for t in source_texts)
    out["repository_indexing"] = {"sources": a.sources, "words": words, "upload_wall_s": round(upload_s, 2),
                                  **smp.result(), "words_per_second": round(words / smp.wall)}
    del ups

    # 2. single documents by size (20 % copied from random sources, in 5 passages)
    per_size = []
    for n in SIZES:
        own = gen.text(int(n * 0.8))
        copied = []
        for _ in range(5):
            src = random.Random(n).choice(source_texts).split()  # noqa: S311
            k = max(8, int(n * 0.04))
            i = random.Random(n + 1).randrange(0, max(1, len(src) - k))  # noqa: S311
            copied.append(" ".join(src[i:i + k]))
        parts = own.split(". ")
        step = max(1, len(parts) // 6)
        for j, c in enumerate(copied):
            parts.insert(min(len(parts), (j + 1) * step + j), c)
        text = ". ".join(parts)
        with Sampler() as smp:
            d, up_s = upload(teacher, f"doc-{n}.txt", text)
            job = wait(teacher, f"/documents/{d['id']}/status")
            proc = stage_times(db, job["id"])
            run, sim_job = similarity(teacher, d["id"], repo)
            sim = stage_times(db, sim_job) if sim_job else {}
        t0 = time.perf_counter()
        teacher.get(f"/documents/{d['id']}/export?format=pdf")
        pdf_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        teacher.get(f"/documents/{d['id']}/export?format=json")
        json_s = time.perf_counter() - t0
        per_size.append({"target_words": n, "words": len(text.split()), "upload_http_s": round(up_s, 3),
                         "processing_stages_s": proc, "processing_total_s": round(sum(proc.values()), 3),
                         "similarity_stages_s": sim, "similarity_total_s": round(sum(sim.values()), 3),
                         "filtered_similarity": (run.get("report") or {}).get("filtered_similarity"),
                         "export_pdf_s": round(pdf_s, 3), "export_json_s": round(json_s, 3), **smp.result()})
        print(json.dumps(per_size[-1]), flush=True)
    out["documents_by_size"] = per_size

    # 3. concurrent documents (2 500 words each)
    texts = [gen.text(2500) for _ in range(a.concurrent)]
    with Sampler() as smp:
        def one(i):
            d, _ = upload(teacher, f"c{i}.txt", texts[i])
            wait(teacher, f"/documents/{d['id']}/status")
            similarity(teacher, d["id"], repo)
        with ThreadPoolExecutor(a.concurrent) as ex:
            list(ex.map(one, range(a.concurrent)))
    out["concurrent_documents"] = {"documents": a.concurrent, "words_each": 2500, **smp.result(),
                                   "documents_per_minute": round(a.concurrent / smp.wall * 60, 1)}

    # 4. assignment batch (1 000 words each, compared within the assignment and with the repository)
    cl = teacher.post("/classrooms", json={"name": "bench"}).json()["id"]
    asg = teacher.post(f"/classrooms/{cl}/assignments", json={"title": "bench"}).json()["id"]
    ids = []
    for i in range(a.batch):
        d, _ = upload(teacher, f"b{i}.txt", gen.text(1000), assignment_id=asg)
        ids.append(d["id"])
    for i in ids:
        wait(teacher, f"/documents/{i}/status")
    with Sampler() as smp:
        runs = teacher.post(f"/assignments/{asg}/similarity/batch", json={}).json()["items"]
        for r in runs:
            if r.get("job_id"):
                wait(teacher, f"/jobs/{r['job_id']}")
    out["assignment_batch"] = {"submissions": a.batch, "words_each": 1000, **smp.result()}

    # 5. AI inference timing of the NON-VALIDATED Phase 3 English artefact (timing only, no quality claim)
    art = ROOT / "ml/models/aidetect-en-1.0.0.json.gz"
    if art.is_file():
        from ag_ai_detection.engine import analyze
        from ag_ai_detection.model import load_artifact
        from ag_ai_detection.windows import Unit

        t0 = time.perf_counter()
        model = load_artifact(art)
        cold = time.perf_counter() - t0
        ai = {"artefact": art.name, "validated": False, "note": "timing only; model failed validation (Phase 3)",
              "cold_load_s": round(cold, 3), "by_size": []}
        for n in SIZES:
            text = gen.text(n)
            units, pos = [], 0
            for s in text.split(". "):
                units.append(Unit(pos, pos + len(s), len(s.split()), "en"))
                pos += len(s) + 2
            t0 = time.perf_counter()
            res = analyze(text, units, {"en": model}, min_words=300)
            ai["by_size"].append({"words": n, "inference_s": round(time.perf_counter() - t0, 3),
                                  "status": res.status})
        out["ai_inference_non_validated"] = ai
    else:
        out["ai_inference_non_validated"] = {"status": "artefact not present; not measured"}

    # 6. database size
    rows = db.execute("select relname, pg_total_relation_size(c.oid) from pg_class c join pg_namespace n "
                      "on n.oid = c.relnamespace where n.nspname='public' and c.relkind='r' "
                      "order by 2 desc limit 8").fetchall()
    out["database"] = {"total_mb": round(db.execute("select pg_database_size(current_database())").fetchone()[0]
                                         / 2**20, 1),
                       "largest_tables_mb": {r: round(s / 2**20, 1) for r, s in rows}}
    out["summary"] = {"processing_plus_similarity_s_by_words": {
        x["target_words"]: round(x["processing_total_s"] + x["similarity_total_s"], 2) for x in per_size},
        "median_upload_http_s": round(statistics.median(x["upload_http_s"] for x in per_size), 3)}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out["summary"]))


if __name__ == "__main__":
    main()
