"""Child-process entry point for sandboxed extraction. Reads a JSON request from stdin and
writes ``{"ok": bool, "result"|"error": ...}`` to the requested output file."""

from __future__ import annotations

import json
import logging
import sys


def execute(request: dict) -> None:
    from .errors import DocumentProcessingError, MalformedDocumentError, ResourceLimitError
    from .extractors import ExtractionOptions, get_extractor
    from .model import DocumentFormat
    from .ocr import TesseractOcr

    ocr_cfg = request.get("ocr") or {}
    ocr = TesseractOcr(command=ocr_cfg.get("command", "tesseract"), languages=ocr_cfg.get("languages", "ell+eng"),
                       enabled=bool(ocr_cfg.get("enabled", True)))
    options = ExtractionOptions(max_pages=request["max_pages"], max_text_chars=request["max_text_chars"], ocr=ocr,
                                ocr_dpi=int(ocr_cfg.get("dpi", 300)), work_dir=request["work_dir"])
    fmt = DocumentFormat(request["format"])
    if fmt == DocumentFormat.PASTE:
        fmt = DocumentFormat.TXT
    # Load parser libraries BEFORE touching the document, so that an environment failure (e.g.
    # shared libraries cannot be mapped under the memory limit) is never blamed on the file.
    try:
        extractor = get_extractor(fmt)
    except (ImportError, MemoryError, OSError) as exc:
        payload = {"ok": False, "error": ResourceLimitError(
            "extraction environment could not start within its resource limits",
            detail={"error": type(exc).__name__}).to_dict()}
        with open(request["output"], "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        return
    try:
        result = extractor.extract(request["path"], options)
        payload = {"ok": True, "result": result.to_dict()}
    except DocumentProcessingError as exc:
        payload = {"ok": False, "error": exc.to_dict()}
    except MemoryError:
        payload = {"ok": False, "error": ResourceLimitError("extraction exceeded its memory limit").to_dict()}
    except RecursionError:
        payload = {"ok": False, "error": MalformedDocumentError("document structure is too deeply nested").to_dict()}
    except Exception as exc:  # noqa: BLE001 - untrusted input: any parser failure is a malformed document
        payload = {"ok": False, "error": MalformedDocumentError(
            "document could not be parsed", detail={"error": type(exc).__name__}).to_dict()}
    with open(request["output"], "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)


def main() -> int:
    logging.basicConfig(level=logging.ERROR, stream=sys.stderr)
    request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    execute(request)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
