"""Seed a dedicated, throw-away database for the Playwright end-to-end suite (apps/web/e2e).

Run only against an empty E2E database (AG_DATABASE_URL must name a database whose name ends
in ``_e2e``). It creates two institutions and four accounts with random passwords, registers the
clearly labelled TEST FIXTURE AI model (tests/fixtures/ai_models.py, which reacts only to an
artificial marker token and is NOT a detector) in the model directory AG_AI_MODEL_DIR, and writes
synthetic test documents plus a ``seed.json`` (credentials, file names) into ``--out``.

Nothing here is a real result: every analysis the suite looks at is produced by the real backend
from these synthetic files during the test run.

    AG_DATABASE_URL=...academicguard_e2e AG_AI_MODEL_DIR=var/e2e/models \\
        .venv/bin/python -m tests.e2e.seed --out apps/web/e2e/.data
"""

from __future__ import annotations

import argparse
import json
import random
import secrets
from pathlib import Path

from ag_core.config import get_settings
from ag_core.db import session_scope
from ag_core.models import RoleCode
from ag_core.services import accounts

from tests.fixtures.ai_models import build_fixture_artifact, fixture_report, marker_paragraph
from tests.fixtures.builders import GREEK_PARAGRAPHS, prose_words

_VOCAB = (
    "archive evidence method student teacher library chapter source review policy history river city council "
    "harvest market winter village journey letter museum record survey answer question careful early modern "
    "public private small large northern southern coastal mountain weather network signal pattern garden "
    "bridge engine harbour school language theory practice result sample measure growth decline trade route "
    "family museum painter novel poem stage audience critic season festival island valley forest desert "
    "railway factory worker union reform election minister treaty border colony empire republic citizen "
    "court judge statute contract witness report editor newspaper printing press reader author volume"
).split()


def _sentences(rng: random.Random, n_words: int) -> str:
    words = [rng.choice(_VOCAB) for _ in range(n_words)]
    out = []
    for i in range(0, n_words, 12):
        chunk = words[i:i + 12]
        chunk[0] = chunk[0].capitalize()
        out.append(" ".join(chunk) + ".")
    return " ".join(out)


def _password() -> str:
    return "E2e-" + secrets.token_urlsafe(18)


def _big_pdf(path: Path, rng: random.Random, text: str) -> None:
    """Write a valid PDF of about 12 MB: English text plus one block of incompressible pixels.

    It exercises an upload above the former 10 MB limit of the web proxy (production-readiness
    audit, finding B1). Every page has a text layer, so no page is sent to OCR.
    """
    from PIL import Image
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    w, h = 1800, 1780  # random RGB pixels do not compress: ~9.6 MB raw, ~12 MB as ASCII85 in the PDF
    image = ImageReader(Image.frombytes("RGB", (w, h), rng.randbytes(w * h * 3)))
    words = text.split()
    lines = [" ".join(words[i:i + 13]) for i in range(0, len(words), 13)]
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle("E2E large appendix (synthetic)")
    for page, chunk in enumerate((lines[:18], lines[18:])):
        block = pdf.beginText(40, 800)
        block.setFont("Helvetica", 10)
        for line in chunk:
            block.textLine(line)
        pdf.drawText(block)
        if page == 0:
            pdf.drawImage(image, 40, 40, width=515, height=500)
        pdf.showPage()
    pdf.save()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    settings = get_settings()
    if not settings.database_url.rstrip("/").endswith("_e2e"):
        raise SystemExit("refusing to seed: AG_DATABASE_URL must point at a database whose name ends in _e2e")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    files = out / "files"
    files.mkdir(exist_ok=True)

    # --- TEST FIXTURE AI model (not a detector) -------------------------------------------------
    model_dir = Path(settings.ai_model_dir)
    model_path = model_dir / "test-fixture-aidetect-e2e.json.gz"
    build_fixture_artifact(model_path)

    creds: dict[str, dict[str, str]] = {}
    with session_scope() as db:
        from ag_core.services.ai_writing import register_model

        entry = register_model(db, model_path.name, fixture_report(model_path))
        inst_a = accounts.create_institution(db, "E2E University A", "e2e-a")
        inst_b = accounts.create_institution(db, "E2E University B", "e2e-b")
        for key, email, name, inst, role, platform in (
            ("platform", "platform.admin@e2e.test", "E2E Platform Admin", None, None, True),
            ("admin", "inst.admin@e2e.test", "E2E Institution Admin", inst_a, RoleCode.INSTITUTION_ADMIN, False),
            ("teacher", "teacher.a@e2e.test", "E2E Teacher A", inst_a, RoleCode.TEACHER, False),
            ("teacherB", "teacher.b@e2e.test", "E2E Teacher B", inst_b, RoleCode.TEACHER, False),
            ("expiry", "expiry@e2e.test", "E2E Session Expiry", inst_a, RoleCode.TEACHER, False),
            ("deletable", "suspend.me@e2e.test", "E2E Suspend Target", inst_a, RoleCode.TEACHER, False),
        ):
            pw = _password()
            user = accounts.create_user(db, email, name, pw, is_platform_admin=platform)
            if inst is not None:
                accounts.add_membership(db, user, inst.id, role)
            creds[key] = {"email": email, "password": pw, "name": name}
        model_status = entry.status

    # --- synthetic documents --------------------------------------------------------------------
    rng = random.Random(20260401)
    source_text = _sentences(rng, 420)
    copied = " ".join(source_text.split()[60:200])  # 140 words copied verbatim from the source
    overlap = "\n\n".join([_sentences(rng, 180), copied, _sentences(rng, 180)])
    marker = "\n\n".join([prose_words(900), marker_paragraph(120), prose_words(300)])
    greek = "\n\n".join(GREEK_PARAGRAPHS * 6 + [prose_words(320, "el")])
    # long Greek file name (UTF-8 bytes stay under the usual 255-byte file-name limit)
    long_name = "Μεταπτυχιακή εργασία ναυσιπλοΐα Αιγαίου και λιμάνια νησιών τον 19ο αιώνα - τελικό σχέδιο v3.txt"
    written = {
        "source": ("e2e-source-article.txt", source_text),
        "overlap": ("e2e-essay-overlap.txt", overlap),
        "marker": ("e2e-essay-marker.txt", marker),
        "greek": ("e2e-greek-essay.txt", greek),
        "longname": (long_name, "\n\n".join(GREEK_PARAGRAPHS * 30)),
        # a large report: ~20,000 words with several copied passages from the source
        "large": ("e2e-large-thesis.txt", "\n\n".join(
            (_sentences(rng, 380) + ("\n\n" + " ".join(source_text.split()[i * 25:i * 25 + 60]) if i % 5 == 0 else ""))
            for i in range(50))),
        "access": ("e2e-access-check.txt", _sentences(rng, 240)),
        "batch1": ("e2e-batch-1.txt", _sentences(rng, 260)),
        "batch2": ("e2e-batch-2.txt", _sentences(rng, 260)),
        "batch3": ("e2e-batch-3.txt", _sentences(rng, 260)),
    }
    names = {}
    for key, (name, text) in written.items():
        (files / name).write_text(text, encoding="utf-8")
        names[key] = name
    # a file that claims to be a PDF but is not one: processing must fail honestly
    (files / "e2e-broken.pdf").write_bytes(b"%PDF-1.7\n" + bytes(rng.randrange(256) for _ in range(4000)))
    names["broken"] = "e2e-broken.pdf"
    # pasted text (Greek UI flow)
    names["paste"] = _sentences(rng, 320)
    # a valid PDF of about 12 MB (above the former 10 MB web-proxy limit)
    _big_pdf(files / "e2e-large-appendix.pdf", rng, _sentences(rng, 600))
    names["big"] = "e2e-large-appendix.pdf"

    (out / "seed.json").write_text(json.dumps({
        "note": "E2E seed: synthetic accounts and files for a throw-away database. Not real data.",
        "accounts": creds, "files": names, "fixture_model_status": model_status,
        "institutions": {"a": "e2e-a", "b": "e2e-b"},
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"seeded: {len(creds)} accounts, fixture model status={model_status}, files in {files}")


if __name__ == "__main__":
    main()
