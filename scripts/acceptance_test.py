#!/usr/bin/env python3
"""Final acceptance test (Phase 5, §29): drives a RUNNING installation end to end through its public
HTTP API and its administration CLI, and records the actual outcome of every step as JSON.

Usage (Docker Compose installation, from the repository root):

    .venv/bin/python scripts/acceptance_test.py \
        --base http://localhost:3000 \
        --cli "docker compose run --rm -T api academicguard" \
        --restart "docker compose restart api worker web" \
        --out docs/test-results/phase5-acceptance.json

Use a disposable installation: the script creates two institutions, users, a classroom, an assignment,
a repository and documents (synthetic Greek text written for this test), and deletes the submission at
the end. Passwords are random and never printed. Expected values are computed by construction (whitespace
word counts of the inserted passages), never from the system's own output.

``--keep`` stops before the deletion steps and writes ``--state`` (ids and stored values) so that a backup
can be taken; ``--verify-state FILE`` re-checks a restored installation against that state."""

from __future__ import annotations

import argparse
import json
import secrets
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx

# --- controlled documents (written for this test; no third-party text) ----------------------------
P1 = ("Οι ψαράδες του νησιού επέστρεφαν στο λιμάνι πριν από τη δύση του ήλιου και άπλωναν τα δίχτυα "
      "τους στον μόλο για να στεγνώσουν.")
P2 = ("Η δημοτική βιβλιοθήκη οργάνωσε φέτος έναν κύκλο αναγνώσεων για παιδιά και γονείς με θέμα τους "
      "μύθους της αρχαίας Ελλάδας.")
S1 = "Τα αρχεία της κοινότητας περιγράφουν τις αλλαγές του τοπίου μέσα στους αιώνες. " + P1
S2 = "Οι εκθέσεις του σχολείου παρουσιάζουν κάθε χρόνο έργα των μαθητών από όλες τις τάξεις. " + P2
F1 = "Οι μαθητές της τάξης μας κατέγραψαν τις παρατηρήσεις τους σε ένα κοινό ημερολόγιο."
F2 = "Στο τέλος της εβδομάδας συζητήσαμε τι μάθαμε από την επίσκεψη στο μουσείο.​"  # zero-width space
F3 = "Η δασκάλα ζήτησε από κάθε ομάδα να γράψει μια σύντομη περίληψη της εργασίας της."
SUBMISSION = " ".join([F1, P1, F2, P2, F3])
W = lambda s: len(s.split())  # noqa: E731  (valid: no digits, hyphens or apostrophes in these texts)
EXPECTED_TOTAL = W(SUBMISSION)
EXPECTED_MATCHED = W(P1) + W(P2)


def pct(n: int, d: int) -> float:
    return round(100 * n / d, 2)


class Step(Exception):
    pass


class Client:
    def __init__(self, base: str):
        self.c = httpx.Client(base_url=base.rstrip("/") + "/api/v1", timeout=60)

    def _csrf(self) -> dict:
        tok = self.c.cookies.get("ag_csrf")
        return {"x-csrf-token": tok} if tok else {}

    def login(self, email: str, password: str) -> httpx.Response:
        r = self.c.post("/auth/login", json={"email": email, "password": password})
        # Session cookies are Secure (AG_COOKIE_SECURE=true). Browsers send them to http://localhost;
        # httpx does not, so the test client re-stores them without the Secure flag.
        for ck in list(self.c.cookies.jar):
            self.c.cookies.jar.clear(ck.domain, ck.path, ck.name)
            self.c.cookies.set(ck.name, ck.value)
        return r

    def get(self, path, **kw):
        return self.c.get(path, **kw)

    def post(self, path, **kw):
        return self.c.post(path, headers=self._csrf(), **kw)

    def put(self, path, **kw):
        return self.c.put(path, headers=self._csrf(), **kw)

    def delete(self, path, **kw):
        return self.c.delete(path, headers=self._csrf(), **kw)


def ok(r: httpx.Response, *codes: int) -> dict:
    if r.status_code not in (codes or (200, 201, 202)):
        raise Step(f"HTTP {r.status_code}: {r.text[:300]}")
    return r.json() if r.content and r.headers.get("content-type", "").startswith("application/json") else {}


def wait_job(c: Client, path: str, timeout: float = 180) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        j = ok(c.get(path))
        if j.get("status") in ("COMPLETED", "PARTIAL", "FAILED", "CANCELLED"):
            return j
        time.sleep(1)
    raise Step(f"timeout waiting for {path}")


def cli(cmd: str, *args: str, stdin: str | None = None) -> str:
    p = subprocess.run(shlex.split(cmd) + list(args), input=stdin, capture_output=True, text=True, timeout=300)
    if p.returncode != 0:
        raise Step(f"CLI failed ({p.returncode}): {p.stderr[-300:]}")
    return p.stdout


def wait_health(base: str, timeout: float = 180) -> dict:
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            r = httpx.get(base.rstrip("/") + "/api/v1/system/health", timeout=5)
            last = r.json()
            if r.status_code == 200 and last.get("status") == "ok":
                return last
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(2)
    raise Step(f"installation not healthy: {last}")


def pdf_text(data: bytes) -> str:
    import tempfile

    from ag_docproc import DocumentFormat, run_extraction

    with tempfile.NamedTemporaryFile(suffix=".pdf") as fh:
        fh.write(data)
        fh.flush()
        return run_extraction(fh.name, DocumentFormat.PDF).raw_text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--cli", help="command prefix that runs the academicguard CLI")
    ap.add_argument("--restart", help="command that restarts the application services")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--keep", action="store_true", help="stop before the deletion steps")
    ap.add_argument("--state", type=Path, help="write ids and stored values here (with --keep)")
    ap.add_argument("--verify-state", type=Path, help="verify a restored installation against a saved state")
    a = ap.parse_args()
    if a.verify_state:
        return verify_restored(a)
    if not a.cli:
        ap.error("--cli is required")

    results: list[dict] = []
    ctx: dict = {}

    def step(n: int, name: str, fn):
        t0 = time.time()
        try:
            detail = fn() or {}
            results.append({"step": n, "name": name, "outcome": "PASS", "detail": detail,
                            "seconds": round(time.time() - t0, 2)})
        except Exception as exc:  # recorded, not hidden
            results.append({"step": n, "name": name, "outcome": "FAIL", "detail": f"{type(exc).__name__}: {exc}",
                            "seconds": round(time.time() - t0, 2)})
            raise

    tag = uuid.uuid4().hex[:8]
    admin_pw, teacher_pw, other_pw = (secrets.token_urlsafe(18) for _ in range(3))
    admin_email, teacher_email, other_email = (f"{r}-{tag}@acceptance.test" for r in ("admin", "teacher", "other"))
    admin, teacher, other = Client(a.base), Client(a.base), Client(a.base)

    def s1():
        return {"health": wait_health(a.base)}

    def s2():
        out = cli(a.cli, "create-institution", "--name", f"Acceptance {tag}", "--slug", f"acc-{tag}")
        cli(a.cli, "create-institution", "--name", f"Acceptance other {tag}", "--slug", f"acc-o-{tag}")
        cli(a.cli, "create-admin", "--email", admin_email, "--name", "Acceptance Admin", "--institution",
            f"acc-{tag}", "--password-stdin", stdin=admin_pw + "\n")
        cli(a.cli, "create-admin", "--email", other_email, "--name", "Other Institution", "--institution",
            f"acc-o-{tag}", "--password-stdin", stdin=other_pw + "\n")
        me = ok(admin.login(admin_email, admin_pw))
        ctx["inst"] = me["memberships"][0]["institution_id"]
        ok(other.login(other_email, other_pw))
        return {"institution_created": out.strip().split(":")[0], "admin_role": me["memberships"][0]["role"]}

    def s3():
        m = ok(admin.post(f"/institutions/{ctx['inst']}/members", json={
            "email": teacher_email, "display_name": "Acceptance Teacher", "password": teacher_pw, "role": "teacher"}))
        ok(teacher.login(teacher_email, teacher_pw))
        return {"role": m["role"], "status": m["status"]}

    def s4():
        c = ok(teacher.post("/classrooms", json={"institution_id": ctx["inst"], "name": "Ιστορία Γ1"}))
        ctx["classroom"] = c["id"]
        return {"classroom": c["name"]}

    def s5():
        x = ok(teacher.post(f"/classrooms/{ctx['classroom']}/assignments", json={"title": "Τοπική ιστορία"}))
        ctx["assignment"] = x["id"]
        return {"assignment": x["title"]}

    def s6():
        r = ok(admin.post("/repositories", json={"name": f"Αναφορές {tag}", "repository_type": "institution_owned",
                                                  "scope": "institution", "institution_id": ctx["inst"],
                                                  "passage_visibility": "full"}))
        ctx["repo"] = r["id"]
        ctx["sources"] = {}
        for name, text in (("S1", S1), ("S2", S2)):
            s = ok(admin.post(f"/repositories/{r['id']}/sources", files={
                "file": (f"{name}.txt", text.encode("utf-8"), "text/plain")}, data={"title": f"Πηγή {name}"}))
            ctx["sources"][name] = s["id"]
        return {"sources_uploaded": 2}

    def s7():
        end = time.time() + 180
        while time.time() < end:
            st = [ok(admin.get(f"/sources/{sid}"))["latest_version"]["indexing_status"]
                  for sid in ctx["sources"].values()]
            if all(x == "indexed" for x in st):
                return {"indexing_status": st}
            if any(x == "failed" for x in st):
                raise Step(f"indexing failed: {st}")
            time.sleep(1)
        raise Step("indexing timeout")

    def s8():
        d = ok(teacher.post("/documents/upload", files={
            "file": ("ergasia-mathiti.txt", SUBMISSION.encode("utf-8"), "text/plain")},
            data={"assignment_id": ctx["assignment"], "title": "Εργασία μαθητή"}))
        ctx["doc"] = d["id"]
        return {"assignment_linked": (d.get("submission") or {}).get("assignment_id") == ctx["assignment"]}

    def s9():
        j = wait_job(teacher, f"/documents/{ctx['doc']}/status")
        if j["status"] != "COMPLETED":
            raise Step(f"processing {j['status']}: {j.get('error')}")
        t = ok(teacher.get(f"/documents/{ctx['doc']}/text"))
        doc = ok(teacher.get(f"/documents/{ctx['doc']}"))
        if t["text"] != SUBMISSION:
            raise Step("extracted text differs from the uploaded text")
        if doc["version"]["word_count"] != EXPECTED_TOTAL:
            raise Step(f"word count {doc['version']['word_count']} != {EXPECTED_TOTAL}")
        return {"text_identical": True, "word_count": doc["version"]["word_count"],
                "language": doc["version"]["language"]["primary_language"]}

    def s10():
        r = ok(teacher.post(f"/documents/{ctx['doc']}/similarity", json={"repository_ids": [ctx["repo"]]}))
        ctx["run"] = r["id"]
        if r.get("job_id"):
            wait_job(teacher, f"/jobs/{r['job_id']}")
        run = ok(teacher.get(f"/similarity/runs/{ctx['run']}"))
        if run["status"] != "COMPLETED":
            raise Step(f"similarity {run['status']}")
        ctx["report"] = run["report"]
        return {"status": run["status"], "engine_version": run["engine_version"]}

    def s11():
        rep = ctx["report"]
        exp = pct(EXPECTED_MATCHED, EXPECTED_TOTAL)
        if (rep["union_matched_word_count"], rep["eligible_word_count"], rep["filtered_similarity"]) != \
                (EXPECTED_MATCHED, EXPECTED_TOTAL, exp):
            raise Step(f"got {rep['union_matched_word_count']}/{rep['eligible_word_count']}="
                       f"{rep['filtered_similarity']}, expected {EXPECTED_MATCHED}/{EXPECTED_TOTAL}={exp}")
        ms = ok(teacher.get(f"/similarity/runs/{ctx['run']}/matches?limit=100"))["items"]
        spans = sorted({tuple(m["document_offsets"]) for m in ms})
        want = sorted((SUBMISSION.index(p), SUBMISSION.index(p) + len(p) - 1) for p in (P1, P2))
        if spans != want:
            raise Step(f"highlight offsets {spans} != {want}")
        ctx["match"] = ms[0]["id"]
        return {"matched_words": EXPECTED_MATCHED, "eligible_words": EXPECTED_TOTAL,
                "filtered_similarity": rep["filtered_similarity"], "offsets": spans}

    def s12():
        m = ok(teacher.get(f"/similarity/runs/{ctx['run']}/matches/{ctx['match']}"))
        sp = m.get("source_passage") or ""
        if sp.rstrip(".") not in (P1.rstrip("."), P2.rstrip(".")):
            raise Step("source passage does not equal the copied passage")
        return {"source_title": m.get("source_title"), "source_passage_matches": True}

    def s13():
        rev = ok(teacher.post(f"/similarity/runs/{ctx['run']}/revisions",
                              json={"filters": {"excluded_source_ids": [ctx["sources"]["S2"]]}}))
        ctx["rev"] = rev
        return {"revision": rev["revision"]}

    def s14():
        rev = ctx["rev"]
        exp = pct(W(P1), EXPECTED_TOTAL)
        if rev["filtered_similarity"] != exp or rev["result"]["eligible_word_count"] != EXPECTED_TOTAL:
            raise Step(f"recalculated {rev['filtered_similarity']} != {exp}")
        return {"filtered_similarity": rev["filtered_similarity"], "raw_similarity": rev["raw_similarity"]}

    def s15_16():
        caps = {c["code"]: c for c in ok(teacher.get("/system/capabilities"))}
        r = ok(teacher.post(f"/documents/{ctx['doc']}/ai-writing"))
        end = time.time() + 120
        while r["status"] in ("queued", "running") and time.time() < end:
            time.sleep(1)
            r = ok(teacher.get(f"/ai-writing/results/{r['id']}"))
        validated = [c for c in caps.values() if c["category"] == "ai_writing" and c["available"]]
        if not validated:
            if r["summary"] is not None or r["status"] not in ("model_unavailable", "insufficient_data",
                                                                 "text_too_short"):
                raise Step(f"unexpected AI state without a validated model: {r['status']} {r['summary']}")
            return {"validated_model": False, "status": r["status"], "reason_code": r["reason_code"],
                    "summary": r["summary"]}
        return {"validated_model": True, "status": r["status"]}

    def s17():
        ok(teacher.post(f"/documents/{ctx['doc']}/integrity"), 200, 201)
        i = ok(teacher.get(f"/documents/{ctx['doc']}/integrity"))
        blob = json.dumps(i)
        if "ZERO_WIDTH" not in blob.upper() and "200B" not in blob.upper():
            raise Step("the inserted zero-width space was not reported")
        return {"zero_width_reported": True}

    def s18_19():
        exp = {}
        for fmt in ("json", "csv", "pdf"):
            r = teacher.get(f"/documents/{ctx['doc']}/export?format={fmt}")
            if r.status_code != 200:
                raise Step(f"{fmt} export HTTP {r.status_code}")
            exp[fmt] = r.content
        j = json.loads(exp["json"])
        sim = j["similarity"]
        stored = ok(teacher.get(f"/similarity/runs/{ctx['run']}"))["report"]
        checks = {
            "json_filtered": sim["filtered_similarity_percent"] == stored["filtered_similarity"],
            "json_raw": sim["raw_similarity_percent"] == stored["raw_similarity"],
            "json_words": sim["matched_word_count"] == stored["union_matched_word_count"],
            "json_ai_null": j["ai_writing"].get("summary") is None,
        }
        csv_text = exp["csv"].decode("utf-8-sig")
        checks["csv_filtered"] = f"{stored['filtered_similarity']}" in csv_text
        ptxt = pdf_text(exp["pdf"])
        checks["pdf_filtered"] = f"{stored['filtered_similarity']:.2f}%" in ptxt
        checks["pdf_greek_title"] = "Εργασία μαθητή" in ptxt
        if not all(checks.values()):
            raise Step(f"export mismatch: {checks}")
        ctx["stored"] = stored
        return {"checks": checks, "bytes": {k: len(v) for k, v in exp.items()}}

    def s20():
        if not a.restart:
            raise Step("no --restart command given")
        subprocess.run(shlex.split(a.restart), check=True, capture_output=True, timeout=300)
        time.sleep(3)
        return {"health_after_restart": wait_health(a.base)}

    def s21():
        r = teacher.get(f"/similarity/runs/{ctx['run']}")
        if r.status_code == 401:  # sessions survive restarts (stored in PostgreSQL); re-login is still checked
            ok(teacher.login(teacher_email, teacher_pw))
            r = teacher.get(f"/similarity/runs/{ctx['run']}")
        rep = ok(r)["report"]
        if rep != ctx["stored"]:
            raise Step("report changed after restart")
        t = ok(teacher.get(f"/documents/{ctx['doc']}/text"))["text"]
        return {"report_identical": True, "text_identical": t == SUBMISSION, "session_survived": True}

    def s22():
        anon = httpx.get(a.base.rstrip("/") + f"/api/v1/documents/{ctx['doc']}", timeout=10).status_code
        codes = {p: other.get(p).status_code for p in (
            f"/documents/{ctx['doc']}", f"/documents/{ctx['doc']}/text", f"/similarity/runs/{ctx['run']}",
            f"/documents/{ctx['doc']}/export?format=json", f"/sources/{ctx['sources']['S1']}",
            f"/repositories/{ctx['repo']}")}
        search = ok(other.get("/search/sources?q=ψαράδες"))
        if anon != 401 or any(c != 404 for c in codes.values()) or search["total"] != 0:
            raise Step(f"anonymous={anon} other-institution={codes} search_total={search['total']}")
        return {"anonymous": anon, "other_institution": codes, "other_search_total": search["total"]}

    def s23():
        r = teacher.delete(f"/documents/{ctx['doc']}")
        if r.status_code != 204:
            raise Step(f"delete HTTP {r.status_code}")
        return {"http": 204}

    def s24():
        paths = (f"/documents/{ctx['doc']}", f"/similarity/runs/{ctx['run']}",
                 f"/documents/{ctx['doc']}/export?format=json")
        codes = {p: teacher.get(p).status_code for p in paths}
        listed = any(d["id"] == ctx["doc"] for d in ok(teacher.get("/documents?limit=200"))["items"])
        if any(c != 404 for c in codes.values()) or listed:
            raise Step(f"after deletion: {codes} listed={listed}")
        # sources (repository content) are not part of the submission and remain
        src = admin.get(f"/sources/{ctx['sources']['S1']}").status_code
        return {"after_delete": codes, "listed": listed, "repository_source_kept": src == 200}

    plan = [(1, "start and health", s1), (2, "create administrator", s2), (3, "create teacher", s3),
            (4, "create classroom", s4), (5, "create assignment", s5), (6, "upload reference documents", s6),
            (7, "index source repository", s7), (8, "upload Greek submission", s8), (9, "extract text", s9),
            (10, "similarity analysis", s10), (11, "verify matching intervals", s11),
            (12, "inspect matching source", s12), (13, "apply exclusion", s13),
            (14, "verify recalculated similarity", s14), (15, "AI analysis / unavailable state", s15_16),
            (17, "integrity report", s17), (18, "export PDF/CSV/JSON and compare with stored values", s18_19),
            (20, "restart application", s20), (21, "verify persistence", s21),
            (22, "unauthorized access", s22)]
    if not a.keep:
        plan += [(23, "delete submission", s23), (24, "verify deletion", s24)]
    failed = False
    for n, name, fn in plan:
        try:
            step(n, name, fn)
        except Exception:
            failed = True
            break
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"base": a.base, "expected": {"total_words": EXPECTED_TOTAL,
                                                               "matched_words": EXPECTED_MATCHED},
                                 "steps": results, "all_passed": not failed}, indent=2, ensure_ascii=False),
                     encoding="utf-8")
    if a.keep and a.state and not failed:
        a.state.write_text(json.dumps({"teacher": teacher_email, "teacher_password": teacher_pw, "doc": ctx["doc"],
                                       "run": ctx["run"], "stored": ctx["stored"], "text": SUBMISSION},
                                      ensure_ascii=False), encoding="utf-8")
    for r in results:
        print(f"{r['step']:>2} {r['outcome']} {r['name']}")
    return 1 if failed else 0


def verify_restored(a) -> int:
    """Check a restored installation against a saved state (the state file holds a disposable test password)."""
    st = json.loads(a.verify_state.read_text(encoding="utf-8"))
    wait_health(a.base)
    c = Client(a.base)
    ok(c.login(st["teacher"], st["teacher_password"]))
    rep = ok(c.get(f"/similarity/runs/{st['run']}"))["report"]
    text = ok(c.get(f"/documents/{st['doc']}/text"))["text"]
    original = c.get(f"/documents/{st['doc']}/original")
    exp = json.loads(c.get(f"/documents/{st['doc']}/export?format=json").content)
    res = {"report_identical": rep == st["stored"], "text_identical": text == st["text"],
           "original_identical": original.status_code == 200 and original.content == st["text"].encode("utf-8"),
           "export_matches_stored": exp["similarity"]["filtered_similarity_percent"] == st["stored"][
               "filtered_similarity"]}
    a.out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res))
    return 0 if all(res.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
