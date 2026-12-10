"""Phase 5: readiness and operational status (observability)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def test_expected_schema_revision_is_the_alembic_head():
    from ag_core.services.operations import EXPECTED_SCHEMA_REVISION

    revs, downs = set(), set()
    for f in (ROOT / "migrations/versions").glob("*.py"):
        src = f.read_text(encoding="utf-8")
        revs.add(re.search(r"^revision\s*(?::\s*str)?\s*=\s*['\"]([^'\"]+)['\"]", src, re.M).group(1))
        m = re.search(r"^down_revision\s*(?::[^=]+)?=\s*['\"]([^'\"]+)['\"]", src, re.M)
        if m:
            downs.add(m.group(1))
    assert revs - downs == {EXPECTED_SCHEMA_REVISION}


def test_ready_reports_components(make_client, db_clean):
    c = make_client()
    r = c.get("/ready")
    assert r.status_code == 200 and r.json()["ready"] is True
    assert set(r.json()["components"]) == {"database", "schema", "broker", "storage"}


def test_ready_is_503_when_the_schema_is_behind(make_client, db_clean, monkeypatch):
    from ag_core.services import operations

    monkeypatch.setattr(operations, "EXPECTED_SCHEMA_REVISION", "9999")
    r = make_client().get("/ready")
    assert r.status_code == 503 and r.json()["components"]["schema"] == "migration_required"


def test_operations_status_is_platform_admin_only_and_contains_no_text(world, make_client, tmp_path):
    from tests.integration.test_similarity import submit

    t = make_client("teacher.a@example.test")
    submit(t, tmp_path, "Secretmarkerword " + "lighthouse keepers polish the great lens " * 20)
    assert t.get("/api/v1/system/operations").status_code == 403
    assert make_client("admin.a@example.test").get("/api/v1/system/operations").status_code == 403
    root = make_client("root@example.test")
    r = root.get("/api/v1/system/operations")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["readiness"]["ready"] is True
    assert body["jobs"]["by_type_and_status"]["DOCUMENT_PROCESSING"]["COMPLETED"] >= 1
    assert body["processing_last_24h"]["DOCUMENT_PROCESSING"]["finished"] >= 1
    assert body["queue"]["depth"] is not None and "responding" in body["workers"]
    assert "Secretmarkerword" not in r.text and "Institution A" not in r.text and "teacher.a" not in r.text
