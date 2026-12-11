"""Password recovery through administrator-issued, single-use reset links (production-readiness audit B3)."""

import hashlib
import json
from datetime import timedelta

import pytest
from ag_core.db import utcnow
from ag_core.models import AuditEvent, AuthSession, PasswordResetToken, RoleCode
from sqlalchemy import select, update

pytestmark = pytest.mark.integration

NEW_PASSWORD = "Νέος κωδικός πρόσβασης 2026!"  # Greek passphrase: strength rules count characters, not bytes


def _issue(api, inst_id, user_id):
    return api.post(f"/api/v1/institutions/{inst_id}/members/{user_id}/password-reset")


def _complete(api, token, password=NEW_PASSWORD):
    return api.post("/api/v1/auth/password-reset", json={"token": token, "new_password": password})


def test_admin_link_sets_new_password_signs_out_everywhere_and_is_single_use(world, make_client, db):
    teacher_session = make_client("teacher.a@example.test")
    admin = make_client("admin.a@example.test")
    r = _issue(admin, world.inst_a.id, world.teacher_a.id)
    assert r.status_code == 201, r.text
    token = r.json()["token"]
    assert len(token) >= 40 and r.headers["cache-control"] == "no-store"

    # only the SHA-256 hash is stored; the token appears in no audit event
    row = db.execute(select(PasswordResetToken).where(PasswordResetToken.user_id == world.teacher_a.id)).scalar_one()
    assert row.token_hash == hashlib.sha256(token.encode()).hexdigest() and row.used_at is None
    assert row.created_by == world.admin_a.id
    events = db.execute(select(AuditEvent).where(AuditEvent.action.like("auth.password_reset%"))).scalars().all()
    assert [e.action for e in events] == ["auth.password_reset_issued"]
    assert all(token not in json.dumps(e.details) for e in events)

    anonymous = make_client()
    assert _complete(anonymous, token).status_code == 204
    assert teacher_session.get("/api/v1/me").status_code == 401  # signed out on every device
    assert make_client().login("teacher.a@example.test").status_code == 401  # old password refused
    assert make_client().login("teacher.a@example.test", NEW_PASSWORD).status_code == 200

    again = _complete(anonymous, token, "Another strong passphrase 99")
    assert again.status_code == 400 and again.json()["error"]["code"] == "PASSWORD_RESET_INVALID"
    db.expire_all()
    actions = {e.action for e in db.execute(select(AuditEvent)).scalars()}
    assert {"auth.password_reset_issued", "auth.password_reset"} <= actions


def test_unknown_replaced_and_expired_links_get_the_same_answer(world, make_client, db):
    admin = make_client("admin.a@example.test")
    first = _issue(admin, world.inst_a.id, world.teacher_a.id).json()["token"]
    second = _issue(admin, world.inst_a.id, world.teacher_a.id).json()["token"]
    anonymous = make_client()
    for token in (first, "x" * 43):
        r = _complete(anonymous, token)
        assert r.status_code == 400 and r.json()["error"]["code"] == "PASSWORD_RESET_INVALID"
    db.execute(update(PasswordResetToken).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    r = _complete(anonymous, second)
    assert r.status_code == 400 and r.json()["error"]["code"] == "PASSWORD_RESET_INVALID"
    assert make_client().login("teacher.a@example.test").status_code == 200  # password unchanged


def test_weak_password_is_refused_and_the_link_stays_usable(world, make_client):
    token = _issue(make_client("admin.a@example.test"), world.inst_a.id, world.teacher_a.id).json()["token"]
    anonymous = make_client()
    weak = _complete(anonymous, token, "short")
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "WEAK_PASSWORD"
    assert _complete(anonymous, token).status_code == 204


def test_deactivated_account_cannot_use_a_link(world, make_client):
    admin = make_client("admin.a@example.test")
    token = _issue(admin, world.inst_a.id, world.teacher_a.id).json()["token"]
    r = admin.patch(f"/api/v1/institutions/{world.inst_a.id}/members/{world.teacher_a.id}",
                    json={"account_active": False})
    assert r.status_code == 200
    r = _complete(make_client(), token)
    assert r.status_code == 400 and r.json()["error"]["code"] == "PASSWORD_RESET_INVALID"
    r = _issue(admin, world.inst_a.id, world.teacher_a.id)
    assert r.status_code == 422 and r.json()["error"]["code"] == "ACCOUNT_INACTIVE"


def test_scope_out_of_institution_members_and_platform_admins_are_404(world, make_client, db):
    from ag_core.services import accounts

    admin = make_client("admin.a@example.test")
    # a teacher of institution B, addressed through either institution
    assert _issue(admin, world.inst_b.id, world.teacher_b.id).status_code == 404
    assert _issue(admin, world.inst_a.id, world.teacher_b.id).status_code == 404
    # a member of A who also belongs to B (outside this admin's scope), and a platform admin who is a member of A
    accounts.add_membership(db, world.teacher_a2, world.inst_b.id, RoleCode.TEACHER)
    accounts.add_membership(db, world.platform_admin, world.inst_a.id, RoleCode.TEACHER)
    db.commit()
    assert _issue(admin, world.inst_a.id, world.teacher_a2.id).status_code == 404
    assert _issue(admin, world.inst_a.id, world.platform_admin.id).status_code == 404
    # a teacher is not an administrator
    teacher = make_client("teacher.a@example.test")
    assert _issue(teacher, world.inst_a.id, world.admin_a.id).status_code == 403
    # own account: use "Change password" instead
    r = _issue(admin, world.inst_a.id, world.admin_a.id)
    assert r.status_code == 422 and r.json()["error"]["code"] == "SELF_PASSWORD_RESET"
    # the platform admin may issue links in any institution
    root = make_client("root@example.test")
    assert _issue(root, world.inst_b.id, world.teacher_b.id).status_code == 201
    assert db.execute(select(PasswordResetToken)).scalars().all()[0].user_id == world.teacher_b.id


def test_reset_clears_the_failed_sign_in_lock(world, make_client):
    locked = make_client()
    for _ in range(5):
        assert locked.login("teacher.a@example.test", "wrong password!!").status_code == 401
    r = locked.login("teacher.a@example.test")
    assert r.status_code == 429 and r.json()["error"]["code"] == "LOGIN_RATE_LIMITED"
    token = _issue(make_client("admin.a@example.test"), world.inst_a.id, world.teacher_a.id).json()["token"]
    assert _complete(make_client(), token).status_code == 204
    assert make_client().login("teacher.a@example.test", NEW_PASSWORD).status_code == 200


def test_cli_reset_password_prints_a_working_link(world, make_client, db):
    from ag_core.cli import app
    from typer.testing import CliRunner

    out = CliRunner().invoke(app, ["reset-password", "--email", "ROOT@example.test", "--base-url",
                                   "https://ag.example.test/"])
    assert out.exit_code == 0, out.output
    link = out.stdout.strip().splitlines()[0]
    assert link.startswith("https://ag.example.test/reset-password#token=")
    token = link.split("#token=", 1)[1]
    assert _complete(make_client(), token).status_code == 204
    assert make_client().login("root@example.test", NEW_PASSWORD).status_code == 200
    assert db.execute(select(AuthSession)).scalars().all()  # the new sign-in created a session

    missing = CliRunner().invoke(app, ["reset-password", "--email", "nobody@example.test"])
    assert missing.exit_code == 1
