"""Object-level authorization: cross-institution and cross-classroom access must be rejected.

Out-of-scope objects answer 404 (not 403) so that identifiers cannot be probed."""

import uuid

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def setup_a(world, make_client, fx):
    """Teacher A owns a classroom, an assignment, a student and a processed document."""
    a = make_client("teacher.a@example.test")
    c = a.post("/api/v1/classrooms", json={"name": "Φυσική Β2"}).json()
    asg = a.post(f"/api/v1/classrooms/{c['id']}/assignments", json={"title": "Εργασία"}).json()
    st = a.post(f"/api/v1/classrooms/{c['id']}/students", json={"count": 1}).json()[0]
    r = a.upload(fx("english.txt"), mime="text/plain", assignment_id=asg["id"], student_id=st["id"])
    assert r.status_code == 201, r.text
    doc = r.json()
    return {"client": a, "classroom": c, "assignment": asg, "student": st, "document": doc,
            "job": doc["job"]["id"]}


def _object_urls(s):
    d, c = s["document"]["id"], s["classroom"]["id"]
    return [
        f"/api/v1/documents/{d}", f"/api/v1/documents/{d}/status", f"/api/v1/documents/{d}/jobs",
        f"/api/v1/documents/{d}/text", f"/api/v1/documents/{d}/blocks", f"/api/v1/documents/{d}/sentences",
        f"/api/v1/documents/{d}/qualification", f"/api/v1/documents/{d}/original",
        f"/api/v1/documents/{d}/analyses", f"/api/v1/jobs/{s['job']}",
        f"/api/v1/classrooms/{c}", f"/api/v1/classrooms/{c}/students", f"/api/v1/classrooms/{c}/teachers",
        f"/api/v1/classrooms/{c}/assignments", f"/api/v1/assignments/{s['assignment']['id']}",
        f"/api/v1/assignments/{s['assignment']['id']}/submissions", f"/api/v1/students/{s['student']['id']}",
    ]


def test_owner_can_read_everything(setup_a):
    for url in _object_urls(setup_a):
        assert setup_a["client"].get(url).status_code == 200, url


def test_cross_institution_reads_rejected(setup_a, make_client):
    other = make_client("teacher.b@example.test")
    for url in _object_urls(setup_a):
        r = other.get(url)
        assert r.status_code == 404, (url, r.status_code)
        assert r.json()["error"]["code"] == "NOT_FOUND"
    assert other.get("/api/v1/documents").json()["total"] == 0
    assert other.get("/api/v1/classrooms").json() == []


def test_cross_institution_writes_rejected(setup_a, make_client, fx):
    s = setup_a
    other = make_client("teacher.b@example.test")
    d, c = s["document"]["id"], s["classroom"]["id"]
    assert other.delete(f"/api/v1/documents/{d}").status_code == 404
    assert other.post(f"/api/v1/jobs/{s['job']}/retry").status_code == 404
    assert other.post(f"/api/v1/jobs/{s['job']}/cancel").status_code == 404
    assert other.post(f"/api/v1/documents/{d}/analyses", json={"engines": ["ai_writing"]}).status_code == 404
    assert other.patch(f"/api/v1/classrooms/{c}", json={"name": "Hijacked"}).status_code == 404
    assert other.post(f"/api/v1/classrooms/{c}/students", json={"count": 1}).status_code == 404
    assert other.post(f"/api/v1/classrooms/{c}/assignments", json={"title": "x"}).status_code == 404
    # uploading into another institution's assignment / classroom / for its student
    r = other.upload(fx("greek.rtf"), mime="application/rtf", assignment_id=s["assignment"]["id"])
    assert r.status_code == 404
    r = other.upload(fx("greek.rtf"), mime="application/rtf", classroom_id=c)
    assert r.status_code == 404
    # the document is untouched
    assert s["client"].get(f"/api/v1/documents/{d}").status_code == 200


def test_cross_institution_admin_rejected(setup_a, make_client, world):
    other_admin = make_client("teacher.b@example.test")
    assert other_admin.get(f"/api/v1/institutions/{world.inst_a.id}/members").status_code in (403, 404)
    admin_a = make_client("admin.a@example.test")
    # institution admin A cannot manage institution B's members
    r = admin_a.patch(f"/api/v1/institutions/{world.inst_b.id}/members/{world.teacher_b.id}",
                      json={"account_active": False})
    assert r.status_code in (403, 404)
    assert make_client().login("teacher.b@example.test").status_code == 200


def test_same_institution_teacher_without_classroom_access(setup_a, make_client):
    colleague = make_client("teacher.a2@example.test")
    for url in _object_urls(setup_a):
        assert colleague.get(url).status_code == 404, url


def test_institution_admin_sees_institution_data(setup_a, make_client):
    admin = make_client("admin.a@example.test")
    for url in _object_urls(setup_a):
        assert admin.get(url).status_code == 200, url


def test_platform_admin_has_no_implicit_document_access(setup_a, make_client):
    root = make_client("root@example.test")
    d = setup_a["document"]["id"]
    assert root.get(f"/api/v1/documents/{d}").status_code == 404
    assert root.get(f"/api/v1/documents/{d}/text").status_code == 404
    assert root.get("/api/v1/admin/institutions").status_code == 200


def test_teacher_cannot_use_platform_admin_endpoints(world, make_client):
    t = make_client("teacher.a@example.test")
    assert t.get("/api/v1/admin/institutions").status_code == 403
    assert t.post("/api/v1/admin/institutions", json={"name": "Evil", "slug": "evil"}).status_code == 403
    r = t.post(f"/api/v1/institutions/{world.inst_a.id}/members",
               json={"email": "x@example.test", "display_name": "X", "password": "long-enough-pass-1",
                     "role": "institution_admin"})
    assert r.status_code == 403


def test_random_ids_are_404(world, make_client):
    t = make_client("teacher.a@example.test")
    for url in (f"/api/v1/documents/{uuid.uuid4()}", f"/api/v1/jobs/{uuid.uuid4()}",
                f"/api/v1/classrooms/{uuid.uuid4()}", f"/api/v1/students/{uuid.uuid4()}"):
        assert t.get(url).status_code == 404
    assert t.get("/api/v1/documents/not-a-uuid").status_code == 422


def test_deactivated_membership_loses_access(setup_a, make_client, world):
    admin = make_client("admin.a@example.test")
    r = admin.patch(f"/api/v1/institutions/{world.inst_a.id}/members/{world.teacher_a.id}",
                    json={"status": "suspended"})
    assert r.status_code == 200, r.text
    t = make_client("teacher.a@example.test")
    assert t.get(f"/api/v1/documents/{setup_a['document']['id']}").status_code == 404


def test_suspending_a_membership_signs_the_member_out(setup_a, make_client, world):
    t = make_client("teacher.a@example.test")
    assert t.get("/api/v1/me").status_code == 200
    admin = make_client("admin.a@example.test")
    r = admin.patch(f"/api/v1/institutions/{world.inst_a.id}/members/{world.teacher_a.id}",
                    json={"status": "suspended"})
    assert r.status_code == 200, r.text
    assert t.get("/api/v1/me").status_code == 401
