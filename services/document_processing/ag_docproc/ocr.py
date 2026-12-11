"""Replaceable local OCR adapter. Only a local Tesseract binary is supported; no document
content is ever sent to a remote OCR service."""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class OcrStatus:
    available: bool
    code: str  # "OCR_AVAILABLE" | "OCR_UNAVAILABLE" | "OCR_LANGUAGE_UNAVAILABLE" | "OCR_DISABLED"
    engine: str
    version: str | None = None
    languages: list[str] = field(default_factory=list)
    missing_languages: list[str] = field(default_factory=list)
    detail: str = ""


@dataclass
class OcrLine:
    text: str
    confidence: float  # mean word confidence 0..100 as reported by the engine
    bbox: tuple[int, int, int, int]  # left, top, right, bottom in image pixels


@dataclass
class OcrPageResult:
    paragraphs: list[list[OcrLine]]
    mean_confidence: float | None
    image_width: int
    image_height: int


class OcrEngine(Protocol):
    def status(self) -> OcrStatus: ...

    def recognize(self, image_path: str) -> OcrPageResult: ...


class TesseractOcr:
    name = "tesseract"

    def __init__(self, command: str = "tesseract", languages: str = "ell+eng", enabled: bool = True,
                 timeout_seconds: int = 120) -> None:
        self.command = command
        self.languages = languages
        self.enabled = enabled
        self.timeout_seconds = timeout_seconds
        self._status: OcrStatus | None = None

    def _resolve(self) -> str | None:
        if os.path.sep in self.command or (os.path.altsep and os.path.altsep in self.command):
            return self.command if os.access(self.command, os.X_OK) else None
        return shutil.which(self.command)

    def status(self) -> OcrStatus:
        if self._status is not None:
            return self._status
        wanted = [lang for lang in self.languages.split("+") if lang]
        if not self.enabled:
            self._status = OcrStatus(False, "OCR_DISABLED", self.name, detail="OCR disabled by configuration")
            return self._status
        exe = self._resolve()
        if not exe:
            self._status = OcrStatus(False, "OCR_UNAVAILABLE", self.name,
                                     detail=f"Tesseract binary '{self.command}' not found")
            return self._status
        env = _ocr_env()
        try:
            ver = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=15, env=env)
            langs = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=15, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            self._status = OcrStatus(False, "OCR_UNAVAILABLE", self.name, detail=f"Tesseract failed to start: {exc}")
            return self._status
        version = (ver.stdout or ver.stderr).splitlines()[0].strip() if (ver.stdout or ver.stderr) else None
        installed = [ln.strip() for ln in langs.stdout.splitlines()[1:] if ln.strip()]
        missing = [lang for lang in wanted if lang not in installed]
        if missing:
            self._status = OcrStatus(False, "OCR_LANGUAGE_UNAVAILABLE", self.name, version, installed, missing,
                                     detail="required Tesseract language data not installed: " + ", ".join(missing))
        else:
            self._status = OcrStatus(True, "OCR_AVAILABLE", self.name, version, installed, [])
        return self._status

    def recognize(self, image_path: str) -> OcrPageResult:
        st = self.status()
        if not st.available:
            raise RuntimeError(st.code)
        exe = self._resolve()
        proc = subprocess.run(
            # TSV is asked for with a variable, not with the "tsv" config file: that file is in the tessdata/configs
            # folder of a system installation, which a bundled language-data folder (the Windows app) does not have;
            # without it Tesseract silently prints plain text instead
            [exe, image_path, "stdout", "-l", self.languages, "--psm", "3", "-c", "tessedit_create_tsv=1"],
            capture_output=True, timeout=self.timeout_seconds, env=_ocr_env(),
        )
        if proc.returncode != 0:
            # Tesseract's own error line (it names the image file, never the recognised text)
            errs = [ln.strip() for ln in proc.stderr.decode("utf-8", errors="replace").splitlines() if ln.strip()]
            raise RuntimeError(f"tesseract exited with {proc.returncode}" + (f": {errs[-1][:200]}" if errs else ""))
        return _parse_tsv(proc.stdout.decode("utf-8", errors="replace"))


def _ocr_env() -> dict[str, str]:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "OMP_THREAD_LIMIT": "1", "LC_ALL": "C.UTF-8"}
    # Windows programs need SYSTEMROOT to start; a bundled Tesseract finds its language data via TESSDATA_PREFIX.
    for name in ("SYSTEMROOT", "TESSDATA_PREFIX"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    return env


def _parse_tsv(tsv: str) -> OcrPageResult:
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    lines: dict[tuple[int, int, int], list[tuple[str, float, tuple[int, int, int, int]]]] = {}
    width = height = 0
    for row in reader:
        try:
            level = int(row["level"])
        except (KeyError, TypeError, ValueError):
            continue
        if level == 1:
            width, height = int(row["width"]), int(row["height"])
        if level != 5:
            continue
        word = (row.get("text") or "").strip()
        conf = float(row.get("conf") or -1)
        if not word or conf < 0:
            continue
        key = (int(row["block_num"]), int(row["par_num"]), int(row["line_num"]))
        left, top = int(row["left"]), int(row["top"])
        box = (left, top, left + int(row["width"]), top + int(row["height"]))
        lines.setdefault(key, []).append((word, conf, box))
    paragraphs: dict[tuple[int, int], list[OcrLine]] = {}
    all_conf: list[float] = []
    for (b, p, _ln), words in sorted(lines.items()):
        text = " ".join(w for w, _, _ in words)
        confs = [c for _, c, _ in words]
        all_conf.extend(confs)
        box = (min(x[2][0] for x in words), min(x[2][1] for x in words),
               max(x[2][2] for x in words), max(x[2][3] for x in words))
        paragraphs.setdefault((b, p), []).append(OcrLine(text, sum(confs) / len(confs), box))
    mean = sum(all_conf) / len(all_conf) if all_conf else None
    return OcrPageResult(list(paragraphs.values()), mean, width, height)
