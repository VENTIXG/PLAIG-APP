"""Production-readiness audit fixes that need the API and the database (B1, B5, B6, B8)."""

import pytest
from ag_core.models import AuditEvent, User
from sqlalchemy import select

pytestmark = pytest.mark.integration


def test_limits_and_about_are_for_signed_in_users(world, make_client):
    import ag_core
    from ag_core.config import get_settings

    anonymous = make_client()
    assert anonymous.get("/api/v1/system/limits").status_code == 401
    assert anonymous.get("/api/v1/system/about").status_code == 401
    teacher = make_client("teacher.a@example.test")
    limits = teacher.get("/api/v1/system/limits").json()
    s = get_settings()
    assert limits == {"max_upload_bytes": s.max_upload_bytes, "max_paste_chars": s.max_paste_chars,
                      "min_document_words": s.min_document_words}
    assert teacher.get("/api/v1/system/about").json() == {"version": ag_core.__version__}
    # the public health check still carries no version
    assert "version" not in anonymous.get("/api/v1/system/health").text


@pytest.fixture
def production_env(monkeypatch):
    """Production settings for one test. get_settings() is cached, so the cache is cleared on both sides."""
    from ag_core.config import get_settings

    for key, value in {"AG_ENVIRONMENT": "production", "AG_SECRET_KEY": "p" * 48,
                       "AG_ALLOW_TEST_FIXTURE_MODELS": "false", "AG_COOKIE_SECURE": "true"}.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()  # monkeypatch restores the test environment right after this fixture


def test_interactive_docs_and_schema_are_not_served_in_production(production_env, db_clean):
    from ag_api.main import create_app
    from ag_core.config import get_settings
    from fastapi.testclient import TestClient

    prod = TestClient(create_app())
    assert prod.get("/api/v1/docs").status_code == 404
    assert prod.get("/api/v1/openapi.json").status_code == 404
    production_env.setenv("AG_API_DOCS_ENABLED", "true")
    get_settings.cache_clear()
    assert TestClient(create_app()).get("/api/v1/openapi.json").status_code == 200


def test_production_startup_refuses_unsafe_cookie_setting(production_env):
    from ag_api.main import create_app
    from ag_core.config import get_settings

    production_env.setenv("AG_COOKIE_SECURE", "false")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="AG_COOKIE_SECURE"):
        create_app()


def test_member_update_checks_the_institution_before_changing_anything(world, make_client, db):
    """B6: account_active used to be applied and committed for a user outside the institution in the URL."""
    admin_a = make_client("admin.a@example.test")
    # teacher_a belongs to A; addressed through B (not administered by admin_a) -> nothing changes
    r = admin_a.patch(f"/api/v1/institutions/{world.inst_b.id}/members/{world.teacher_a.id}",
                      json={"account_active": False})
    assert r.status_code == 404
    # teacher_b belongs to B; addressed through A -> not a member of A
    r = admin_a.patch(f"/api/v1/institutions/{world.inst_a.id}/members/{world.teacher_b.id}",
                      json={"account_active": False, "status": "suspended"})
    assert r.status_code == 404
    db.expire_all()
    assert db.get(User, world.teacher_a.id).is_active and db.get(User, world.teacher_b.id).is_active
    assert not db.execute(select(AuditEvent).where(AuditEvent.action.in_(
        ["user.deactivate", "membership.status"]))).scalars().all()
    # the legitimate change still works
    r = admin_a.patch(f"/api/v1/institutions/{world.inst_a.id}/members/{world.teacher_a.id}",
                      json={"account_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
