import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

pytestmark = pytest.mark.integration


def _cfg():
    from pathlib import Path

    return Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))


def test_upgrade_creates_schema_and_seeds_roles(migrated_db):
    engine = create_engine(migrated_db)
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        roles = {r[0] for r in conn.execute(text("SELECT code FROM roles"))}
    engine.dispose()
    expected = {"institutions", "users", "roles", "institution_memberships", "auth_sessions", "login_attempts",
                "classrooms", "classroom_members", "students", "classroom_enrollments", "assignments", "submissions",
                "documents", "document_versions", "document_texts", "document_blocks", "document_sentences",
                "qualifying_assessments", "qualifying_segments", "analysis_jobs", "analysis_job_stages",
                "analysis_runs", "model_registry_entries", "source_repositories", "audit_events", "app_config",
                "retention_policies", "storage_deletions"}
    assert expected <= tables
    assert roles == {"institution_admin", "teacher"}


def test_models_match_migrations(migrated_db):
    from ag_core.db import Base, include_schema_name

    engine = create_engine(migrated_db)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(
            conn, opts={"compare_type": True, "include_name": include_schema_name}), Base.metadata)
    engine.dispose()
    assert diff == []


def test_downgrade_and_reupgrade(migrated_db, db_clean):
    cfg = _cfg()
    command.downgrade(cfg, "base")
    engine = create_engine(migrated_db)
    with engine.connect() as conn:
        assert "documents" not in inspect(conn).get_table_names()
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert "documents" in inspect(conn).get_table_names()
    engine.dispose()
