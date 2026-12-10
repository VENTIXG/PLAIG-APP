"""Document integrity inspection: stores observable character/formatting signals as flags with
evidence. Flags are independent of similarity and AI-writing results and never establish intent."""

from __future__ import annotations

import uuid

from ag_integrity import INSPECTOR_VERSION, BlockInfo, inspect
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, get_document
from ..errors import Conflict
from ..models import (
    AnalysisEngine,
    AnalysisRun,
    AnalysisRunStatus,
    DocumentBlock,
    DocumentText,
    IntegrityFlag,
    IntegrityInspection,
    ProcessingStatus,
)
from .documents import latest_version


def run_inspection(db: Session, p: Principal, document_id: uuid.UUID, request_id: str | None = None
                   ) -> IntegrityInspection:
    doc = get_document(db, p, document_id)
    v = latest_version(db, doc.id)
    if v.processing_status not in (ProcessingStatus.PROCESSED, ProcessingStatus.PARTIAL):
        raise Conflict("The document has not been processed yet", code="DOCUMENT_NOT_PROCESSED",
                       details={"processing_status": v.processing_status})
    dt = db.get(DocumentText, v.id)
    text = dt.raw_text if dt else ""
    blocks = [BlockInfo(b.start_offset, b.end_offset, b.block_type, b.block_metadata or {}) for b in db.execute(
        select(DocumentBlock).where(DocumentBlock.version_id == v.id).order_by(DocumentBlock.seq)).scalars()]
    result = inspect(text, blocks, v.extraction_metadata or {}, v.detected_format)
    insp = IntegrityInspection(document_version_id=v.id, inspector_version=result["inspector_version"],
                               confusables_version=result["confusables_version"], coverage=result["coverage"],
                               flag_count=len(result["flags"]), requested_by_user_id=p.id)
    db.add(insp)
    db.flush()
    if result["flags"]:
        db.execute(insert(IntegrityFlag), [
            {"id": uuid.uuid4(), "inspection_id": insp.id, "code": f["code"], "severity": f["severity"],
             "start_offset": f["start"], "end_offset": f["end"], "count": f["count"], "evidence": f["evidence"],
             "explanation": f["explanation"], "legitimate_explanations": f["legitimate_explanations"]}
            for f in result["flags"]])
    counts: dict[str, int] = {}
    for f in result["flags"]:
        counts[f["code"]] = counts.get(f["code"], 0) + 1
    db.add(AnalysisRun(document_version_id=v.id, engine=AnalysisEngine.INTEGRITY, engine_version=INSPECTOR_VERSION,
                       status=AnalysisRunStatus.COMPLETED, status_reason=None,
                       result_summary={"integrity_inspection_id": str(insp.id), "flag_count": len(result["flags"]),
                                       "flag_codes": counts, "coverage": result["coverage"],
                                       "interpretation": result["interpretation"]},
                       requested_by_user_id=p.id))
    audit.record(db, "integrity.inspect", actor_id=p.id, institution_id=doc.institution_id, target_type="document",
                 target_id=doc.id, request_id=request_id, details={"flags": len(result["flags"])})
    return insp


def latest_inspection(db: Session, p: Principal, document_id: uuid.UUID) -> tuple[IntegrityInspection | None, list]:
    doc = get_document(db, p, document_id)
    v = latest_version(db, doc.id)
    insp = db.execute(select(IntegrityInspection).where(IntegrityInspection.document_version_id == v.id)
                      .order_by(IntegrityInspection.created_at.desc()).limit(1)).scalar_one_or_none()
    if insp is None:
        return None, []
    flags = list(db.execute(select(IntegrityFlag).where(IntegrityFlag.inspection_id == insp.id)
                            .order_by(IntegrityFlag.start_offset.nulls_first(), IntegrityFlag.code)).scalars())
    return insp, flags


def inspection_out(insp: IntegrityInspection, flags: list[IntegrityFlag], raw_text: str | None = None) -> dict:
    return {
        "id": str(insp.id), "version_id": str(insp.document_version_id),
        "inspector_version": insp.inspector_version, "confusables_version": insp.confusables_version,
        "coverage": insp.coverage, "flag_count": insp.flag_count, "created_at": insp.created_at.isoformat(),
        "interpretation": ("Flags are observations for human review. They do not establish intent or misconduct "
                           "and do not affect similarity or AI-writing results."),
        "flags": [{"id": str(f.id), "code": f.code, "severity": f.severity, "start": f.start_offset,
                   "end": f.end_offset, "count": f.count, "evidence": f.evidence, "explanation": f.explanation,
                   "legitimate_explanations": f.legitimate_explanations} for f in flags],
    }
