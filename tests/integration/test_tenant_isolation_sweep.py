"""Phase 5: systematic tenant-isolation sweep.

Institution A creates one object of every kind. Users of institution B (a teacher and an institution
admin) then call EVERY API route that takes a path parameter, with A's real identifiers substituted, and
every HTTP method the route supports. No call may succeed, GET calls must answer 404 (out of scope is
indistinguishable from nonexistent), and no response may contain A's marker text. Search and cache headers
are checked as well."""

from __future__ import annotations

import re
import uuid

import pytest

from tests.integration.test_similarity import add_src, mk_repo, run, submit

pytestmark = pytest.mark.integration
MARKER = "Zyxwvutsr"  # unique token in A's titles and text


@pytest.fixture
def tenant_a(world, make_client, tmp_path, db):
    from ag_core.models import RoleCode
    from ag_core.services import accounts

    from tests.conftest import PASSWORD

    admin_b = accounts.create_user(db, "admin.b@example.test", "admin b", PASSWORD)
    accounts.add_membership(db, admin_b, world.inst_b.id, RoleCode.INSTITUTION_ADMIN)
    db.commit()
    adm = make_client("admin.a@example.test")
    t = make_client("teacher.a@example.test")
    ids: dict[str, str] = {"institution_id": str(world.inst_a.id), "user_id": str(world.teacher_a.id)}
    repo = mk_repo(adm, name=f"Repo {MARKER}", passage_visibility="full")
    ids["repository_id"] = repo["id"]
    src = add_src(adm, repo["id"], tmp_path, "s", f"{MARKER} " + "lighthouse keepers polish the great lens " * 30,
                  title=f"Source {MARKER}")
    ids["source_id"] = src["id"]
    perm = adm.post(f"/api/v1/repositories/{repo['id']}/permissions",
                    json={"permission": "view", "user_id": str(world.teacher_a2.id)})
    assert perm.status_code == 201, perm.text
    ids["permission_id"] = perm.json()["id"]
    cl = t.post("/api/v1/classrooms", json={"name": f"Class {MARKER}"}).json()
    ids["classroom_id"] = cl["id"]
    ids["assignment_id"] = t.post(f"/api/v1/classrooms/{cl['id']}/assignments",
                                  json={"title": f"Assignment {MARKER}"}).json()["id"]
    st = t.post(f"/api/v1/classrooms/{cl['id']}/students", json={"count": 1})
    assert st.status_code == 201, st.text
    ids["student_id"] = st.json()[0]["id"]
    doc = submit(t, tmp_path, f"{MARKER} " + "lighthouse keepers polish the great lens " * 30,
                 assignment_id=ids["assignment_id"])
    ids["document_id"] = doc["id"]
    ids["job_id"] = doc["job"]["id"]
    r = run(t, doc["id"])
    ids["run_id"] = r["id"]
    ms = t.get(f"/api/v1/similarity/runs/{r['id']}/matches").json()["items"]
    ids["match_id"] = ms[0]["id"]
    ids["result_id"] = t.post(f"/api/v1/documents/{doc['id']}/ai-writing").json()["id"]
    t.post(f"/api/v1/documents/{doc['id']}/integrity")
    rev = t.post(f"/api/v1/documents/{doc['id']}/review/entries",
                 json={"kind": "student_explanation", "body": f"explanation {MARKER}", "start_offset": 0,
                       "end_offset": 5})
    assert rev.status_code == 201, rev.text
    ids["entry_id"] = rev.json()["entries"][0]["id"]
    return ids


def routes():
    """Every documented operation with a path parameter (taken from the OpenAPI schema)."""
    from ag_api.main import create_app

    for path, ops in create_app().openapi()["paths"].items():
        if "{" in path:
            for m in sorted(ops):
                if m in ("get", "post", "put", "patch", "delete"):
                    yield m.upper(), path


def fill(path: str, ids: dict) -> str | None:
    names = re.findall(r"{(\w+)}", path)
    if not all(n in ids for n in names):
        return None
    return re.sub(r"{(\w+)}", lambda m: ids[m.group(1)], path)


def test_no_route_reveals_or_changes_another_institutions_objects(world, make_client, tenant_a):
    tb = make_client("teacher.b@example.test")
    ab = make_client("admin.b@example.test")
    checked, skipped, failures = 0, [], []
    for method, tpl in routes():
        if tpl.startswith("/api/v1/models/") or tpl.startswith("/api/v1/admin/models/"):
            continue  # the model registry is global by design (no institution data)
        url = fill(tpl, tenant_a)
        if url is None:
            skipped.append(tpl)
            continue
        for who, cl in (("teacher_b", tb), ("admin_b", ab)):
            kw = {"json": {}} if method in ("POST", "PUT", "PATCH") else {}
            r = getattr(cl, method.lower())(url, **kw)
            checked += 1
            body = r.text
            if 200 <= r.status_code < 300 or MARKER in body:
                failures.append((who, method, tpl, r.status_code, body[:120]))
            elif method == "GET" and r.status_code != 404:
                failures.append((who, method, tpl, r.status_code, "GET must be 404"))
            elif r.status_code not in (403, 404, 405, 409, 422):
                failures.append((who, method, tpl, r.status_code, body[:120]))
    assert not failures, failures
    assert checked > 100, checked
    assert not skipped, skipped


def test_objects_are_unchanged_after_the_sweep(world, make_client, tenant_a):
    t = make_client("teacher.a@example.test")
    tb = make_client("teacher.b@example.test")
    for method, tpl in routes():
        url = fill(tpl, tenant_a)
        if url and method in ("DELETE", "POST", "PUT", "PATCH"):
            getattr(tb, method.lower())(url, **({"json": {}} if method != "DELETE" else {}))
    assert t.get(f"/api/v1/documents/{tenant_a['document_id']}").status_code == 200
    assert t.get(f"/api/v1/similarity/runs/{tenant_a['run_id']}").json()["status"] == "COMPLETED"
    assert t.get(f"/api/v1/repositories/{tenant_a['repository_id']}").status_code == 200


def test_search_and_listings_do_not_leak_and_responses_are_not_cacheable(world, make_client, tenant_a):
    tb = make_client("teacher.b@example.test")
    r = tb.get(f"/api/v1/search/sources?q={MARKER}")
    assert r.status_code == 200 and r.json()["total"] == 0
    assert r.headers.get("Cache-Control") == "no-store"
    for url in ("/api/v1/documents", "/api/v1/repositories", "/api/v1/classrooms", "/api/v1/overview"):
        resp = tb.get(url)
        assert resp.status_code == 200 and MARKER not in resp.text, url
        assert resp.headers.get("Cache-Control") == "no-store"
    bulk = tb.post("/api/v1/exports/documents", json={"document_ids": [tenant_a["document_id"]], "format": "json"})
    assert bulk.status_code == 404 and MARKER not in bulk.text
    x = tb.get(f"/api/v1/overview?classroom_id={tenant_a['classroom_id']}")
    assert MARKER not in x.text and x.status_code in (200, 404)
    assert uuid.UUID(tenant_a["document_id"])
