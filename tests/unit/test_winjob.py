"""Windows extraction sandbox (ag_docproc.winjob): run only on Windows (the CI job `windows`)."""

import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Job Objects")


def _child(code: str) -> subprocess.Popen:
    # the child waits for a line on stdin, so it is in the job before it allocates or computes anything
    return subprocess.Popen([sys.executable, "-I", "-c", f"import sys; sys.stdin.readline()\n{code}"],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def test_memory_limit_stops_the_child_and_is_reported():
    from ag_docproc.winjob import Job

    with Job(memory_bytes=128 * 1024 * 1024, cpu_seconds=60) as job:
        # grows step by step, as an extraction does, until the job refuses more memory
        proc = _child("chunks = []\nwhile True: chunks.append(bytearray(4 * 1024 * 1024))")
        job.assign(proc.pid)
        _, err = proc.communicate(b"go\n", timeout=60)
        assert proc.returncode != 0
        assert b"MemoryError" in err
        assert job.hit_limit()


def test_cpu_limit_ends_the_job():
    from ag_docproc.winjob import Job

    with Job(memory_bytes=512 * 1024 * 1024, cpu_seconds=1) as job:
        proc = _child("while True: pass")
        job.assign(proc.pid)
        start = time.monotonic()
        proc.communicate(b"go\n", timeout=60)
        assert proc.returncode != 0
        assert time.monotonic() - start < 30
        assert job.hit_limit()


def test_closing_the_job_kills_the_child_and_its_children():
    from ag_docproc.winjob import Job

    job = Job(memory_bytes=512 * 1024 * 1024, cpu_seconds=60)
    proc = _child("import subprocess, sys, time\n"
                  "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
                  "time.sleep(120)")
    job.assign(proc.pid)
    proc.stdin.write(b"go\n")
    proc.stdin.flush()
    time.sleep(1.5)
    job.close()
    proc.wait(timeout=15)
    assert proc.returncode != 0


def test_extraction_runs_inside_the_job(fx):
    from ag_docproc import DocumentFormat, run_extraction

    r = run_extraction(str(fx("greek_english.pdf")), DocumentFormat.PDF)
    assert any("\u0370" <= ch <= "\u03ff" for ch in r.raw_text)  # the Greek text of the fixture
    assert any("a" <= ch <= "z" for ch in r.raw_text)


def test_extraction_over_its_memory_limit_is_a_resource_error(fx):
    from ag_docproc import DocumentFormat, SandboxLimits, run_extraction
    from ag_docproc.errors import ResourceLimitError

    with pytest.raises(ResourceLimitError):
        run_extraction(str(fx("greek_english.pdf")), DocumentFormat.PDF,
                       limits=SandboxLimits(memory_bytes=24 * 1024 * 1024))


def test_ocr_of_a_scanned_page_inside_and_outside_the_job(fx):
    """The desktop app OCRs scanned pages inside the Job Object: compare with the same extraction without it."""
    from ag_docproc import DocumentFormat, run_extraction
    from ag_docproc.ocr import TesseractOcr

    status = TesseractOcr().status()
    if not status.available:
        pytest.skip(f"Tesseract with ell+eng not available: {status.code} {status.detail}")
    results = {}
    for isolate in (False, True):
        r = run_extraction(str(fx("scanned.pdf")), DocumentFormat.PDF, isolate=isolate)
        results["job" if isolate else "no job"] = (str(r.status), [p.status for p in r.pages],
                                                   [(w.code, w.message) for w in r.warnings], "Καλημέρα" in r.raw_text)
    assert all(found for *_, found in results.values()), results


def test_tesseract_tsv_is_read_on_windows(fx, tmp_path):
    """The OCR adapter's own call (environment, arguments, TSV parsing) on a rendered scanned page."""
    import os

    import pypdfium2 as pdfium
    from ag_docproc.ocr import TesseractOcr, _ocr_env, _parse_tsv

    ocr = TesseractOcr()
    if not ocr.status().available:
        pytest.skip("Tesseract with ell+eng not available")
    img = tmp_path / "page.png"
    pdf = pdfium.PdfDocument(str(fx("scanned.pdf")))
    pdf[0].render(scale=300 / 72).to_pil().save(img)
    pdf.close()
    runs = {}
    for name, env in (("adapter env", _ocr_env()), ("full env", dict(os.environ))):
        argv = [ocr._resolve(), str(img), "stdout", "-l", "ell+eng", "--psm", "3", "-c", "tessedit_create_tsv=1"]
        proc = subprocess.run(argv, capture_output=True, timeout=120, env=env)
        out = proc.stdout.decode("utf-8", errors="replace")
        runs[name] = {"rc": proc.returncode, "stderr": proc.stderr.decode("utf-8", errors="replace")[-400:],
                      "stdout_head": out[:600], "paragraphs": len(_parse_tsv(out).paragraphs)}
    assert runs["adapter env"]["paragraphs"] > 0, runs
