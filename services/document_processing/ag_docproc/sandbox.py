"""Run untrusted-document extraction in a resource-limited child process.

Isolation provided:
* separate process (a parser crash or memory blow-up cannot take down the worker)
* Linux: RLIMIT_AS (address space), RLIMIT_CPU, RLIMIT_FSIZE, RLIMIT_CORE=0
* Windows: a Job Object with a per-process memory limit and a CPU-time limit (ag_docproc/winjob.py)
* wall-clock timeout; the whole process group / job (including Tesseract) is killed on expiry
* minimal environment (no credentials or service URLs are inherited)
* results are exchanged through a file in a private scratch directory

NOT provided (documented in docs/SECURITY.md): network namespace isolation, seccomp, or a
separate user. Deployments should run the worker container with a read-only root filesystem
and without egress to the internet.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass

from .errors import ExtractionTimeoutError, ResourceLimitError, SandboxError, error_from_dict
from .model import DocumentFormat, ExtractionResult


@dataclass(frozen=True)
class SandboxLimits:
    memory_bytes: int = 2 * 1024 * 1024 * 1024
    cpu_seconds: int = 300
    wall_seconds: int = 600
    max_file_bytes: int = 512 * 1024 * 1024


@dataclass(frozen=True)
class OcrConfig:
    enabled: bool = True
    command: str = "tesseract"
    languages: str = "ell+eng"
    dpi: int = 300


def _limits_preexec(limits: SandboxLimits):
    def apply() -> None:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (limits.memory_bytes, limits.memory_bytes))
        resource.setrlimit(resource.RLIMIT_CPU, (limits.cpu_seconds, limits.cpu_seconds + 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (limits.max_file_bytes, limits.max_file_bytes))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return apply


def run_extraction(
    path: str,
    fmt: DocumentFormat,
    *,
    max_pages: int = 800,
    max_text_chars: int = 5_000_000,
    ocr: OcrConfig | None = None,
    limits: SandboxLimits | None = None,
    isolate: bool = True,
) -> ExtractionResult:
    limits = limits or SandboxLimits()
    ocr = ocr or OcrConfig()
    work = tempfile.mkdtemp(prefix="ag-extract-")
    try:
        request = {
            "path": os.path.abspath(path),
            "format": str(fmt),
            "max_pages": max_pages,
            "max_text_chars": max_text_chars,
            "ocr": ocr.__dict__,
            "work_dir": work,
            "output": os.path.join(work, "result.json"),
        }
        if not isolate:
            from .sandbox_runner import execute

            execute(request)
        elif sys.platform == "win32":
            _run_windows(request, limits, work)
        else:
            _run_posix(request, limits, work)
        out_path = request["output"]
        if not os.path.exists(out_path):
            raise SandboxError("extraction process produced no result")
        with open(out_path, encoding="utf-8") as fh:
            payload = json.load(fh)
        if not payload.get("ok"):
            raise error_from_dict(payload.get("error") or {})
        return ExtractionResult.from_dict(payload["result"])
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _run_posix(request: dict, limits: SandboxLimits, work: str) -> None:
    """Linux and other POSIX systems: rlimits set in the child, its own process group killed afterwards."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": work,
        "TMPDIR": work,
        "LC_ALL": "C.UTF-8",
        "PYTHONHASHSEED": "0",
        "OMP_THREAD_LIMIT": "1",
    }
    # the language data Tesseract uses inside the sandbox is the one the OCR capability check reported
    if os.environ.get("TESSDATA_PREFIX"):
        env["TESSDATA_PREFIX"] = os.environ["TESSDATA_PREFIX"]
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-I", "-m", "ag_docproc.sandbox_runner"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=env,
        cwd=work,
        preexec_fn=_limits_preexec(limits),  # noqa: PLW1509 - required for rlimits
        start_new_session=True,  # child leads its own process group
    )
    try:
        proc.communicate(json.dumps(request).encode(), timeout=limits.wall_seconds)
    except subprocess.TimeoutExpired as exc:
        _kill_group(proc.pid)
        proc.wait()
        raise ExtractionTimeoutError(f"extraction exceeded {limits.wall_seconds}s") from exc
    finally:
        _kill_group(proc.pid)  # reap any stray grandchildren (e.g. Tesseract)
    if proc.returncode < 0:
        sig = -proc.returncode
        if sig in (signal.SIGXCPU, signal.SIGKILL):
            raise ResourceLimitError("extraction exceeded its CPU or memory limit", detail={"signal": sig})
        raise SandboxError("extraction process terminated by a signal", detail={"signal": sig})


def _run_windows(request: dict, limits: SandboxLimits, work: str) -> None:
    """Windows: the child is placed in a Job Object (ag_docproc.winjob) with a per-process memory limit and a
    CPU-time limit, before it receives the request; closing the job kills it and everything it started.
    Windows has no equivalent of RLIMIT_FSIZE: the output file is bounded by max_text_chars instead."""
    from .winjob import Job

    env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
        "TEMP": work,
        "TMP": work,
        "USERPROFILE": work,
        "PYTHONHASHSEED": "0",
        "PYTHONUTF8": "1",
        "OMP_THREAD_LIMIT": "1",
    }
    if os.environ.get("TESSDATA_PREFIX"):
        env["TESSDATA_PREFIX"] = os.environ["TESSDATA_PREFIX"]
    create_no_window = 0x08000000
    with Job(memory_bytes=limits.memory_bytes, cpu_seconds=limits.cpu_seconds) as job:
        proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            [sys.executable, "-I", "-m", "ag_docproc.sandbox_runner"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=env,
            cwd=work,
            creationflags=create_no_window,
        )
        try:
            # The child only reads the request (and so the document path) from stdin: it is inside the job
            # before it can open the document.
            job.assign(proc.pid)
        except OSError as exc:
            proc.kill()
            proc.wait()
            raise SandboxError("extraction process could not be placed under resource limits") from exc
        try:
            proc.communicate(json.dumps(request).encode(), timeout=limits.wall_seconds)
        except subprocess.TimeoutExpired as exc:
            job.kill()
            proc.wait()
            raise ExtractionTimeoutError(f"extraction exceeded {limits.wall_seconds}s") from exc
        if proc.returncode != 0 and not os.path.exists(request["output"]):
            if job.hit_limit():
                raise ResourceLimitError("extraction exceeded its CPU or memory limit",
                                         detail={"exit_code": proc.returncode})
            raise SandboxError("extraction process ended abnormally", detail={"exit_code": proc.returncode})


def _kill_group(pgid: int) -> None:
    """Kill the child's process group (the child was started with start_new_session=True,
    so its pgid equals its pid and never includes this process)."""
    if pgid <= 1 or pgid == os.getpgid(0):
        return
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
