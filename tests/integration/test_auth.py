from datetime import timedelta

import pytest
from ag_core.models import AuditEvent, AuthSession, LoginAttempt, User
from sqlalchemy import func, select, update

from tests.conftest import PASSWORD

pytestmark = pytest.mark.integration


def test_account_creation_hashes_with_argon2id(world, db):
    u = db.get(User, world.teacher_a.id)
    assert u.password_hash.startswith("$argon2id$")
    assert PASSWORD not in u.password_hash


def test_weak_password_rejected(db):
    from ag_core.errors import ValidationFailed
    from ag_core.services import accounts

    with pytest.raises(ValidationFailed) as e:
        accounts.create_user(db, "weak@example.test", "Weak", "short")
    assert e.value.code == "WEAK_PASSWORD"


def test_duplicate_email_rejected_case_insensitive(world, db):
    from ag_core.errors import Conflict
    from ag_core.services import accounts

    with pytest.raises(Conflict):
        accounts.create_user(db, "TEACHER.A@example.test", "Dup", PASSWORD)


def test_login_logout_flow(world, make_client):
    api = make_client()
    r = api.login("teacher.a@example.test")
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == "teacher.a@example.test"
    assert body["memberships"][0]["role"] == "teacher"
    assert "password_hash" not in r.text
    cookie = r.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookie if c.startswith("ag_session="))
    assert "HttpOnly" in session_cookie and "SameSite=lax" in session_cookie
    assert api.get("/api/v1/auth/session").status_code == 200
    assert api.post("/api/v1/auth/logout").status_code == 204
    assert api.get("/api/v1/auth/session").status_code == 401


def test_logout_revokes_server_side(world, make_client, db):
    api = make_client("teacher.a@example.test")
    token = api.c.cookies.get("ag_session")
    api.post("/api/v1/auth/logout")
    # replaying the old cookie must fail even if a client kept it
    other = make_client()
    other.c.cookies.set("ag_session", token)
    assert other.get("/api/v1/me").status_code == 401


def test_incorrect_credentials(world, make_client):
    api = make_client()
    r = api.login("teacher.a@example.test", "wrong-password-123")
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CREDENTIALS"
    r2 = api.login("nobody@example.test", "wrong-password-123")
    assert r2.status_code == 401 and r2.json()["error"]["code"] == "INVALID_CREDENTIALS"  # no account enumeration


def test_login_rate_limiting(world, make_client, db):
    api = make_client()
    for _ in range(5):
        assert api.login("teacher.a@example.test", "wrong-password-123").status_code == 401
    r = api.login("teacher.a@example.test")  # correct password is still refused while limited
    assert r.status_code == 429 and r.json()["error"]["code"] == "LOGIN_RATE_LIMITED"
    assert db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.succeeded.is_(False))) == 5


def test_unauthenticated_requests_rejected(world, make_client):
    api = make_client()
    for url in ("/api/v1/me", "/api/v1/documents", "/api/v1/classrooms", "/api/v1/system/capabilities"):
        r = api.get(url)
        assert r.status_code == 401 and r.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


def test_csrf_required_for_state_changes(world, make_client):
    api = make_client("teacher.a@example.test")
    r = api.c.post("/api/v1/classrooms", json={"name": "No CSRF"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_FAILED"
    r = api.c.post("/api/v1/classrooms", json={"name": "Bad CSRF"}, headers={"X-CSRF-Token": "forged"})
    assert r.status_code == 403
    assert api.post("/api/v1/classrooms", json={"name": "With CSRF"}).status_code == 201


def test_session_idle_and_absolute_expiry(world, make_client, db):
    api = make_client("teacher.a@example.test")
    db.execute(update(AuthSession).values(last_seen_at=func.now() - timedelta(hours=3)))
    db.commit()
    r = api.get("/api/v1/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "SESSION_EXPIRED"

    api2 = make_client("teacher.a2@example.test")
    db.execute(update(AuthSession).where(AuthSession.revoked_at.is_(None)).values(
        expires_at=func.now() - timedelta(seconds=1)))
    db.commit()
    assert api2.get("/api/v1/me").status_code == 401


def test_account_deactivation_revokes_sessions(world, make_client, db):
    teacher = make_client("teacher.a@example.test")
    admin = make_client("admin.a@example.test")
    r = admin.patch(f"/api/v1/institutions/{world.inst_a.id}/members/{world.teacher_a.id}",
                    json={"account_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert teacher.get("/api/v1/me").status_code == 401
    assert make_client().login("teacher.a@example.test").status_code == 401


def test_password_change(world, make_client):
    api = make_client("teacher.a@example.test")
    other_session = make_client("teacher.a@example.test")
    r = api.post("/api/v1/me/password", json={"current_password": "nope-nope-nope", "new_password": "x" * 14})
    assert r.status_code == 401
    r = api.post("/api/v1/me/password", json={"current_password": PASSWORD,
                                              "new_password": "new-secure-passphrase-42"})
    assert r.status_code == 204
    assert api.get("/api/v1/me").status_code == 200  # current session kept
    assert other_session.get("/api/v1/me").status_code == 401  # other sessions revoked
    assert make_client().login("teacher.a@example.test", "new-secure-passphrase-42").status_code == 200


def test_no_public_registration(make_client, db_clean):
    api = make_client()
    for url in ("/api/v1/auth/register", "/api/v1/users", "/api/v1/signup"):
        assert api.c.post(url, json={"email": "x@example.test", "password": PASSWORD}).status_code in (404, 405)


def test_admin_cli_creates_admin(db_clean, db):
    from ag_core.cli import app
    from typer.testing import CliRunner

    res = CliRunner().invoke(app, ["create-institution", "--name", "Uni", "--slug", "uni-cli"])
    assert res.exit_code == 0, res.output
    res = CliRunner().invoke(app, ["create-admin", "--email", "ops@example.test", "--institution", "uni-cli",
                                   "--password-stdin"], input=PASSWORD + "\n")
    assert res.exit_code == 0, res.output
    u = db.execute(select(User).where(User.email == "ops@example.test")).scalar_one()
    assert u.is_platform_admin and len(u.memberships) == 1


def test_login_audited_without_secrets(world, make_client, db):
    make_client().login("teacher.a@example.test", "wrong-password-123")
    make_client("teacher.a@example.test")
    events = db.execute(select(AuditEvent).where(AuditEvent.action == "auth.login")).scalars().all()
    assert {e.outcome for e in events} == {"success", "failure"}
    for e in events:
        assert "wrong-password" not in str(e.details) and PASSWORD not in str(e.details)
