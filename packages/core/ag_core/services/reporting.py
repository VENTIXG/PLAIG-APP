"""Report assembly and export (Phase 4).

A report bundle is assembled only from stored results the caller may read:

* similarity — the latest completed run of the document's latest version, its latest report
  revision (the caller's active exclusions) and its verified matches. Source passages appear
  only when the caller may view that repository's passages (the same redaction as the API).
* AI writing — the latest result, with the low-range reporting policy applied for the caller.
* integrity — the latest inspection.
* review — the caller's own private review, and only when requested.

Nothing is recomputed or combined here: similarity, AI-writing and integrity results stay in
separate sections with their own statuses, and an engine without a result is reported as such.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, get_document
from ..models import AiWritingResult, DocumentText, SimilarityRun
from . import ai_writing as ai_service
from . import integrity as integrity_service
from . import reviews as review_service
from . import similarity as sim_service
from .documents import latest_version
from .provider_status import provider_statuses

REPORT_FORMAT_VERSION = "report-1"
MAX_EXPORTED_MATCHES = 300
FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"

GENERAL_LIMITATIONS = [
    "Similarity coverage is limited to the sources indexed in this installation's repositories that the "
    "requester may use; no internet, publisher or third-party submission corpus is searched.",
    "A matching source is not necessarily the original or the source actually used.",
    "Similarity, AI-writing and integrity results are separate indications for human review; they are never "
    "combined into one score and do not establish misconduct.",
]


def _latest_similarity_run(db: Session, version_id: uuid.UUID) -> SimilarityRun | None:
    return db.execute(select(SimilarityRun).where(SimilarityRun.document_version_id == version_id,
                                                  SimilarityRun.status.in_(["COMPLETED", "PARTIAL"]))
                      .order_by(SimilarityRun.created_at.desc()).limit(1)).scalar_one_or_none()


def _similarity_section(db: Session, p: Principal, version_id: uuid.UUID) -> dict:
    run = _latest_similarity_run(db, version_id)
    if run is None:
        return {"status": "not_run", "detail": "No completed similarity run for this version."}
    rev = sim_service.latest_revision(db, run.id)
    report = rev.result if rev else {}
    matches, total = sim_service.list_matches(db, p, run.id, limit=MAX_EXPORTED_MATCHES, include_passages=True)
    titles = {m.get("source_id") or m.get("compared_version_id"): m.get("source_title") for m in matches}
    excluded = {x["match_id"] for x in report.get("excluded_matches", [])}
    sources = [{**s, "title": titles.get(s["source_id"])} for s in report.get("sources", [])]
    return {
        "status": run.status, "run_id": str(run.id), "engine_version": run.engine_version,
        "revision": rev.revision if rev else None, "scoring_version": report.get("scoring_version"),
        "raw_similarity_percent": report.get("raw_similarity"),
        "filtered_similarity_percent": report.get("filtered_similarity"),
        "document_word_count": report.get("document_word_count"),
        "eligible_word_count": report.get("eligible_word_count"),
        "matched_word_count": report.get("union_matched_word_count"),
        "exact_matched_word_count": report.get("exact_matched_word_count"),
        "approximate_matched_word_count": report.get("approximate_matched_word_count"),
        "group_word_counts": report.get("group_word_counts"),
        "filters": report.get("filters"),
        "sources": sources,
        "coverage": run.coverage,
        "matches_total": total, "matches_exported": len(matches),
        "matches": [{k: m.get(k) for k in (
            "id", "kind", "matched_words", "document_offsets", "match_group", "quote_status", "citation_status",
            "source_role", "target_type", "source_title", "source_url", "repository_type", "document_passage",
            "source_passage", "source_passage_redacted")} | {"excluded": m["id"] in excluded} for m in matches],
        "primary_source_rule": report.get("primary_source_rule"),
    }


def _ai_section(db: Session, p: Principal, version_id: uuid.UUID) -> dict:
    row = db.execute(select(AiWritingResult).where(AiWritingResult.document_version_id == version_id)
                     .order_by(AiWritingResult.created_at.desc()).limit(1)).scalar_one_or_none()
    if row is None:
        return {"status": "not_run", "detail": "No AI-writing analysis was requested for this version."}
    suppressed = ai_service.is_suppressed(row, p)
    out = {"status": row.status, "reason_code": row.reason_code, "engine_version": row.engine_version,
           "language": row.language, "qualifying_words": row.qualifying_words, "analyzed_words": row.analyzed_words,
           "model": row.model_info, "summary": ai_service.suppressed_summary(row) if suppressed else row.summary,
           "explanation": ai_service.SUPPRESSED_EXPLANATION if suppressed else row.explanation,
           "limitations": row.limitations or [], "suppressed": suppressed, "flagged_passages": []}
    if row.summary is not None and not suppressed:
        text = db.get(DocumentText, version_id)
        raw = text.raw_text if text else None
        out["flagged_passages"] = [
            {"seq": w.seq, "start_offset": w.start_offset, "end_offset": w.end_offset, "word_count": w.word_count,
             "label": w.label, "text": raw[w.start_offset:w.end_offset] if raw is not None else None}
            for w in ai_service.windows_of(db, row.id) if w.label == "ai_consistent"]
    return out


def _integrity_section(db: Session, p: Principal, document_id: uuid.UUID) -> dict:
    insp, flags = integrity_service.latest_inspection(db, p, document_id)
    if insp is None:
        return {"status": "not_run", "detail": "No integrity inspection was run for this version."}
    out = integrity_service.inspection_out(insp, flags)
    out["status"] = "completed"
    return out


def build_report(db: Session, p: Principal, document_id: uuid.UUID, *, include_review: bool = False) -> dict:
    doc = get_document(db, p, document_id)
    v = latest_version(db, doc.id)
    lang = (v.language or {}).get("primary_language") if v.language else None
    translated = next((x for x in provider_statuses() if x.get("kind") == "translation"), None)
    bundle = {
        "format_version": REPORT_FORMAT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "document": {"id": str(doc.id), "title": doc.title, "version_id": str(v.id),
                     "version_number": v.version_number, "original_filename": v.original_filename,
                     "format": v.detected_format, "submitted_at": doc.created_at.isoformat(),
                     "processed_at": v.processed_at.isoformat() if v.processed_at else None,
                     "processing_status": v.processing_status, "language": lang, "word_count": v.word_count,
                     "page_count": v.page_count},
        "similarity": _similarity_section(db, p, v.id),
        "translated_similarity": {"status": "unavailable",
                                  "detail": (translated or {}).get("reason") or "Not configured."},
        "ai_writing": _ai_section(db, p, v.id),
        "integrity": _integrity_section(db, p, doc.id),
        "limitations": GENERAL_LIMITATIONS,
    }
    if include_review:
        version, review = review_service.get_review(db, p, doc.id)
        bundle["review"] = review_service.review_dict(db, version, review)
    return bundle


def record_export(db: Session, p: Principal, document_id: uuid.UUID, fmt: str, include_review: bool,
                  request_id: str | None) -> None:
    doc = get_document(db, p, document_id)
    audit.record(db, "report.export", actor_id=p.id, institution_id=doc.institution_id, target_type="document",
                 target_id=doc.id, request_id=request_id, details={"format": fmt, "include_review": include_review})


# --------------------------------------------------------------------------- serializers


def _cell(value) -> str:
    """CSV cell that a spreadsheet cannot evaluate as a formula."""
    if value is None:
        return ""
    s = str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


CSV_COLUMNS = ["section", "record", "reference", "start_offset", "end_offset", "word_count", "category", "status",
               "source_title", "source_url", "value"]


def to_csv(bundle: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)

    def row(**kw):
        w.writerow([_cell(kw.get(c)) for c in CSV_COLUMNS])

    d = bundle["document"]
    for k in ("id", "title", "original_filename", "format", "language", "word_count", "submitted_at",
              "processed_at", "processing_status"):
        row(section="document", record="field", reference=k, value=d.get(k))
    row(section="report", record="field", reference="generated_at", value=bundle["generated_at"])
    sim = bundle["similarity"]
    row(section="similarity", record="status", status=sim["status"])
    if sim["status"] != "not_run":
        for k in ("filtered_similarity_percent", "raw_similarity_percent", "eligible_word_count",
                  "matched_word_count", "revision"):
            row(section="similarity", record="metric", reference=k, value=sim.get(k))
        for s in sim["sources"]:
            row(section="similarity", record="source", reference=s["source_id"], word_count=s.get("matched_words"),
                source_title=s.get("title"), value=s.get("matched_percent"))
        for m in sim["matches"]:
            off = m.get("document_offsets") or [None, None]
            row(section="similarity", record="match", reference=m["id"], start_offset=off[0], end_offset=off[1],
                word_count=m["matched_words"], category=f"group {m['match_group']} / {m['kind']}",
                status="excluded" if m["excluded"] else "counted", source_title=m.get("source_title"),
                source_url=m.get("source_url"))
    ai = bundle["ai_writing"]
    row(section="ai_writing", record="status", status=ai["status"], reference=ai.get("reason_code"),
        value=ai.get("explanation") or ai.get("detail"))
    for p in ai.get("flagged_passages", []):
        row(section="ai_writing", record="passage", reference=p["seq"], start_offset=p["start_offset"],
            end_offset=p["end_offset"], word_count=p["word_count"], category=p["label"])
    integ = bundle["integrity"]
    row(section="integrity", record="status", status=integ["status"])
    for f in integ.get("flags", []):
        row(section="integrity", record="flag", reference=f["code"], start_offset=f["start"], end_offset=f["end"],
            category=f["severity"], value=f["explanation"])
    if "review" in bundle:
        rv = bundle["review"]
        row(section="review", record="status", status=rv["status"])
        for e in rv["entries"]:
            row(section="review", record=e["kind"], start_offset=e["start_offset"], end_offset=e["end_offset"],
                category=e["engine"], value=e["body"])
    return buf.getvalue()


def to_json(bundle: dict) -> str:
    return json.dumps(bundle, ensure_ascii=False, indent=2, default=str)


SUMMARY_COLUMNS = ["document_id", "title", "submitted_at", "language", "word_count", "processing_status",
                   "similarity_status", "filtered_similarity_percent", "raw_similarity_percent",
                   "ai_writing_status", "ai_writing_indication", "integrity_flags", "review_status"]


def summary_row(db: Session, p: Principal, document_id: uuid.UUID) -> dict:
    b = build_report(db, p, document_id, include_review=True)
    ai = b["ai_writing"]
    return {"document_id": b["document"]["id"], "title": b["document"]["title"],
            "submitted_at": b["document"]["submitted_at"], "language": b["document"]["language"],
            "word_count": b["document"]["word_count"], "processing_status": b["document"]["processing_status"],
            "similarity_status": b["similarity"]["status"],
            "filtered_similarity_percent": b["similarity"].get("filtered_similarity_percent"),
            "raw_similarity_percent": b["similarity"].get("raw_similarity_percent"),
            "ai_writing_status": ai["status"],
            "ai_writing_indication": (ai.get("summary") or {}).get("document_indication"),
            "integrity_flags": b["integrity"].get("flag_count"), "review_status": b["review"]["status"]}


def bulk_export(db: Session, p: Principal, document_ids: list[uuid.UUID], fmt: str,
                request_id: str | None = None) -> str:
    ids = list(dict.fromkeys(document_ids))
    for i in ids:  # every id must be in scope: out of scope -> 404 for the whole request
        get_document(db, p, i)
    rows = [summary_row(db, p, i) for i in ids]
    audit.record(db, "report.bulk_export", actor_id=p.id, target_type="documents", request_id=request_id,
                 details={"format": fmt, "documents": len(ids)})
    if fmt == "json":
        return json.dumps({"format_version": REPORT_FORMAT_VERSION, "items": rows}, ensure_ascii=False, indent=2)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(SUMMARY_COLUMNS)
    for r in rows:
        w.writerow([_cell(r[c]) for c in SUMMARY_COLUMNS])
    return buf.getvalue()


# --------------------------------------------------------------------------- PDF


PDF_LABELS = {
    "en": {"title": "Analysis report", "document": "Document", "generated": "Generated", "filename": "File",
           "language": "Language", "words": "Words", "submitted": "Submitted", "similarity": "Similarity",
           "ai": "AI-writing analysis", "integrity": "Integrity inspection", "translated": "Translated similarity",
           "limitations": "Limitations", "review": "Reviewer notes (private)", "status": "Status",
           "filtered": "Similarity (with exclusions)", "raw": "Similarity (no exclusions)",
           "eligible": "Eligible words", "sources": "Sources", "matches": "Matched passages",
           "exclusions": "Active exclusions", "none": "none", "redacted": "source passage not available to you",
           "model": "Model", "explanation": "Explanation", "flags": "Observations", "not_run": "Not run",
           "excluded": "excluded", "passages": "Passages", "coverage": "Search coverage",
           "separate": "The sections below are independent. They are not combined into a single score and do not "
                       "establish misconduct."},
    "el": {"title": "Αναφορά ανάλυσης", "document": "Έγγραφο", "generated": "Δημιουργήθηκε", "filename": "Αρχείο",
           "language": "Γλώσσα", "words": "Λέξεις", "submitted": "Υποβλήθηκε", "similarity": "Ομοιότητα",
           "ai": "Ανάλυση γραφής με ΤΝ", "integrity": "Έλεγχος ακεραιότητας αρχείου",
           "translated": "Ομοιότητα μετάφρασης", "limitations": "Περιορισμοί",
           "review": "Σημειώσεις αξιολογητή (ιδιωτικές)", "status": "Κατάσταση",
           "filtered": "Ομοιότητα (με εξαιρέσεις)", "raw": "Ομοιότητα (χωρίς εξαιρέσεις)",
           "eligible": "Λέξεις προς έλεγχο", "sources": "Πηγές", "matches": "Αντιστοιχισμένα αποσπάσματα",
           "exclusions": "Ενεργές εξαιρέσεις", "none": "καμία",
           "redacted": "το απόσπασμα της πηγής δεν είναι διαθέσιμο σε εσάς", "model": "Μοντέλο",
           "explanation": "Επεξήγηση", "flags": "Παρατηρήσεις", "not_run": "Δεν εκτελέστηκε",
           "excluded": "εξαιρείται", "passages": "Αποσπάσματα", "coverage": "Κάλυψη αναζήτησης",
           "separate": "Οι ενότητες είναι ανεξάρτητες. Δεν συνδυάζονται σε ενιαία βαθμολογία και δεν αποδεικνύουν "
                       "παράπτωμα."},
}


def _fonts() -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if "AGSans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("AGSans", str(FONT_DIR / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("AGSans-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
    return "AGSans", "AGSans-Bold"


def to_pdf(bundle: dict, language: str = "en") -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    L = PDF_LABELS.get(language, PDF_LABELS["en"])
    regular, bold = _fonts()
    ink = colors.HexColor("#1d2430")
    muted = colors.HexColor("#5a6472")
    rule = colors.HexColor("#d7dbe1")
    base = ParagraphStyle("base", fontName=regular, fontSize=9.5, leading=13.5, textColor=ink, alignment=TA_LEFT)
    small = ParagraphStyle("small", parent=base, fontSize=8.2, leading=11, textColor=muted)
    h1 = ParagraphStyle("h1", parent=base, fontName=bold, fontSize=16, leading=20, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=base, fontName=bold, fontSize=11.5, leading=15, spaceBefore=12, spaceAfter=4)
    quote = ParagraphStyle("quote", parent=base, leftIndent=8, textColor=ink, fontSize=9, leading=12.5)

    def P(text, style=base):
        return Paragraph(escape("" if text is None else str(text)).replace("\n", "<br/>"), style)

    def kv(rows):
        t = Table([[P(k, small), P(v)] for k, v in rows], colWidths=[48 * mm, None], hAlign="LEFT")
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, rule),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        return t

    def pct(v):
        return "—" if v is None else f"{v:.2f}%"

    d = bundle["document"]
    story = [P(L["title"], h1), P(d["title"], ParagraphStyle("t", parent=base, fontSize=11, leading=15)),
             Spacer(1, 6),
             kv([(L["filename"], d["original_filename"]), (L["submitted"], d["submitted_at"]),
                 (L["language"], d["language"] or "—"), (L["words"], d["word_count"]),
                 (L["generated"], bundle["generated_at"]), ("ID", d["id"])]),
             Spacer(1, 6), P(L["separate"], small)]

    sim = bundle["similarity"]
    story.append(P(L["similarity"], h2))
    if sim["status"] == "not_run":
        story.append(P(f"{L['status']}: {L['not_run']}"))
    else:
        f = sim.get("filters") or {}
        active = [k for k, v in f.items() if (isinstance(v, bool) and v and k != "include_approximate")
                  or (isinstance(v, list) and v)]
        story.append(kv([(L["status"], sim["status"]), (L["filtered"], pct(sim.get("filtered_similarity_percent"))),
                         (L["raw"], pct(sim.get("raw_similarity_percent"))),
                         (L["eligible"], sim.get("eligible_word_count")),
                         (L["exclusions"], ", ".join(active) or L["none"]),
                         (L["coverage"], ", ".join(str(r.get("name") or r.get("id")) for r in
                                                   (sim.get("coverage") or {}).get("repositories", [])) or "—")]))
        if sim["sources"]:
            story.append(P(L["sources"], ParagraphStyle("h3", parent=base, fontName=bold, spaceBefore=6)))
            for s in sim["sources"][:60]:
                story.append(P(f"{s.get('title') or s['source_id']} — {s.get('matched_words')} · "
                               f"{pct(s.get('matched_percent'))}", small))
        if sim["matches"]:
            story.append(P(L["matches"], ParagraphStyle("h3b", parent=base, fontName=bold, spaceBefore=6)))
            for m in sim["matches"][:120]:
                head = (f"[{m['document_offsets'][0]}–{m['document_offsets'][1]}] {m['matched_words']} · "
                        f"{m['kind']} · group {m['match_group']} · {m.get('source_title') or '—'}"
                        + (f" · {L['excluded']}" if m["excluded"] else ""))
                story.append(P(head, small))
                story.append(P(m.get("document_passage"), quote))
                if m.get("source_passage_redacted"):
                    story.append(P(f"({L['redacted']})", small))
                story.append(Spacer(1, 3))

    story.append(P(L["translated"], h2))
    story.append(P(bundle["translated_similarity"]["detail"], small))

    ai = bundle["ai_writing"]
    story.append(P(L["ai"], h2))
    rows = [(L["status"], ai["status"])]
    if ai.get("model"):
        rows.append((L["model"], ", ".join(f"{m.get('name')} {m.get('version')}" for m in ai["model"])))
    rows.append((L["explanation"], ai.get("explanation") or ai.get("detail") or "—"))
    story.append(kv(rows))
    for p in ai.get("flagged_passages", [])[:80]:
        story.append(P(f"[{p['start_offset']}–{p['end_offset']}] {p['word_count']}", small))
        story.append(P(p.get("text"), quote))
    for lim in ai.get("limitations", []):
        story.append(P(f"• {lim}", small))

    integ = bundle["integrity"]
    story.append(P(L["integrity"], h2))
    if integ["status"] == "not_run":
        story.append(P(f"{L['status']}: {L['not_run']}"))
    else:
        story.append(P(integ.get("interpretation"), small))
        for fl in integ.get("flags", []):
            story.append(P(f"{fl['code']} ({fl['severity']}) — {fl['explanation']}"))
            if fl.get("legitimate_explanations"):
                story.append(P("; ".join(fl["legitimate_explanations"]), small))

    if "review" in bundle:
        rv = bundle["review"]
        story.append(P(L["review"], h2))
        story.append(P(f"{L['status']}: {rv['status']}"))
        for e in rv["entries"]:
            story.append(P(f"{e['kind']} · {e['created_at']}", small))
            story.append(P(e["body"], quote))

    story.append(P(L["limitations"], h2))
    for lim in bundle["limitations"]:
        story.append(P(f"• {lim}", small))

    buf = io.BytesIO()

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(muted)
        canvas.drawString(18 * mm, 10 * mm, f"AcademicGuard AI · {d['id']}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, str(doc_.page))
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title=f"{L['title']} — {d['title']}", author="AcademicGuard AI")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
