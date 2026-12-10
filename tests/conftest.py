"""Shared test configuration.

Integration tests require PostgreSQL (``AG_TEST_DATABASE_URL``, default: local
``academicguard_test``). The database schema is created by running the real Alembic migrations.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

import pytest

_STORAGE = tempfile.mkdtemp(prefix="ag-test-storage-")
TEST_DB_URL = os.environ.get(
    "AG_TEST_DATABASE_URL", "postgresql+psycopg://academicguard:academicguard_dev@localhost:5432/academicguard_test")

os.environ.update({
    "AG_ENVIRONMENT": "test",
    "AG_DATABASE_URL": TEST_DB_URL,
    # an isolated Redis database so tests never touch a development broker/queue
    "AG_REDIS_URL": os.environ.get("AG_TEST_REDIS_URL", "redis://localhost:6379/15"),
    "AG_STORAGE_ROOT": _STORAGE,
    "AG_SECRET_KEY": "test-secret-key-not-for-production",
    "AG_COOKIE_SECURE": "false",
    "AG_JOB_DISPATCH": "inline",
    "AG_ARGON2_TIME_COST": "1",
    "AG_ARGON2_MEMORY_KIB": "8192",
    "AG_ARGON2_PARALLELISM": "1",
    "AG_EXTRACTION_WALL_SECONDS": "120",
    "AG_LOG_LEVEL": "INFO",
    "AG_ALLOW_TEST_FIXTURE_MODELS": "true",
    # rate limits are exercised by test_rate_limits.py; disabled elsewhere (shared users within a minute)
    "AG_API_RATE_LIMIT_WRITE_PER_MINUTE": "0",
    "AG_API_RATE_LIMIT_SEARCH_PER_MINUTE": "0",
    "AG_API_RATE_LIMIT_EXPORT_PER_MINUTE": "0",
})

from tests.fixtures import builders  # noqa: E402

PASSWORD = "correct-horse-battery-9"


@pytest.fixture(scope="session")
def fixtures_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("fixtures")


# ----------------------------------------------------------------------------- database


def _db_available() -> bool:
    try:
        import psycopg

        url = TEST_DB_URL.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(url, connect_timeout=3):
            return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="session")
def migrated_db():
    if not _db_available():
        pytest.skip("PostgreSQL test database is not reachable (set AG_TEST_DATABASE_URL)")
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    engine = create_engine(TEST_DB_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    engine.dispose()
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(cfg, "head")
    yield TEST_DB_URL


@pytest.fixture
def db_clean(migrated_db):
    from ag_core.db import Base, reset_engine
    from sqlalchemy import create_engine, text

    engine = create_engine(migrated_db)
    tables = [t.name for t in Base.metadata.sorted_tables if t.name != "roles"]
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY CASCADE"))
    engine.dispose()
    reset_engine()
    yield
    reset_engine()


@pytest.fixture
def db(db_clean):
    from ag_core.db import SessionLocal

    session = SessionLocal()
    yield session
    session.close()


# ----------------------------------------------------------------------------- domain factories


class World:
    """Two institutions, each with an admin and teachers, for authorization tests."""

    def __init__(self, db):
        from ag_core.models import RoleCode
        from ag_core.services import accounts

        self.db = db
        self.inst_a = accounts.create_institution(db, "Institution A", f"inst-a-{uuid.uuid4().hex[:6]}")
        self.inst_b = accounts.create_institution(db, "Institution B", f"inst-b-{uuid.uuid4().hex[:6]}")
        self.platform_admin = accounts.create_user(db, "root@example.test", "Platform Admin", PASSWORD,
                                                   is_platform_admin=True)
        self.admin_a = self._user("admin.a@example.test", self.inst_a.id, RoleCode.INSTITUTION_ADMIN)
        self.teacher_a = self._user("teacher.a@example.test", self.inst_a.id, RoleCode.TEACHER)
        self.teacher_a2 = self._user("teacher.a2@example.test", self.inst_a.id, RoleCode.TEACHER)
        self.teacher_b = self._user("teacher.b@example.test", self.inst_b.id, RoleCode.TEACHER)
        db.commit()

    def _user(self, email, inst_id, role):
        from ag_core.services import accounts

        u = accounts.create_user(self.db, email, email.split("@")[0], PASSWORD)
        accounts.add_membership(self.db, u, inst_id, role)
        return u


@pytest.fixture
def world(db):
    return World(db)


# ----------------------------------------------------------------------------- HTTP


class ApiClient:
    def __init__(self, client):
        self.c = client
        self.csrf = None

    def login(self, email, password=PASSWORD):
        r = self.c.post("/api/v1/auth/login", json={"email": email, "password": password})
        if r.status_code == 200:
            self.csrf = r.json()["csrf_token"]
        return r

    def _h(self, headers=None):
        h = dict(headers or {})
        if self.csrf:
            h.setdefault("X-CSRF-Token", self.csrf)
        return h

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, **kw):
        kw["headers"] = self._h(kw.get("headers"))
        return self.c.post(url, **kw)

    def patch(self, url, **kw):
        kw["headers"] = self._h(kw.get("headers"))
        return self.c.patch(url, **kw)

    def put(self, url, **kw):
        kw["headers"] = self._h(kw.get("headers"))
        return self.c.put(url, **kw)

    def delete(self, url, **kw):
        kw["headers"] = self._h(kw.get("headers"))
        return self.c.delete(url, **kw)

    def upload(self, path, *, filename=None, mime="application/octet-stream", **fields):
        with open(path, "rb") as fh:
            return self.post("/api/v1/documents/upload",
                             files={"file": (filename or Path(path).name, fh, mime)},
                             data={k: str(v) for k, v in fields.items() if v is not None})


@pytest.fixture
def make_client(db_clean):
    from ag_api.main import create_app
    from fastapi.testclient import TestClient

    clients = []

    def factory(email: str | None = None) -> ApiClient:
        tc = TestClient(create_app())
        clients.append(tc)
        api = ApiClient(tc)
        if email:
            r = api.login(email)
            assert r.status_code == 200, r.text
        return api

    yield factory
    for tc in clients:
        tc.close()


@pytest.fixture
def fx(fixtures_dir):
    """Deterministic document fixtures built once per session directory."""
    d = fixtures_dir
    files = {}

    def get(name: str) -> Path:
        if name in files:
            return files[name]
        p = d / name
        if not p.exists():
            _build(name, p)
        files[name] = p
        return p

    return get


def _build(name: str, p: Path) -> None:
    b = builders
    if name == "greek_english.pdf":
        b.build_pdf(p, b.GREEK_PARAGRAPHS + b.ENGLISH_PARAGRAPHS, title="Ακαδημαϊκή Ακεραιότητα")
    elif name == "encrypted.pdf":
        b.build_pdf(p, b.ENGLISH_PARAGRAPHS, password="s3cret-pass")
    elif name == "scanned.pdf":
        b.build_image_only_pdf(p, ["Καλημέρα σε όλους τους φοιτητές", "Academic integrity matters"])
    elif name == "scanned_plus_text.pdf":
        b.build_image_only_pdf(p, ["Καλημέρα σε όλους"], extra_text_page=b.ENGLISH_PARAGRAPHS)
    elif name == "rich.docx":
        b.build_rich_docx(p)
    elif name == "formatting.docx":
        b.build_formatting_docx(p)
    elif name == "greek.rtf":
        b.build_rtf_greek(p)
    elif name == "english.txt":
        p.write_text("\n\n".join(b.ENGLISH_PARAGRAPHS), encoding="utf-8")
    elif name == "greek_cp1253.txt":
        p.write_bytes("\n\n".join(b.GREEK_PARAGRAPHS).encode("cp1253"))
    elif name == "greek_bom.txt":
        p.write_bytes(b"\xef\xbb\xbf" + "\n\n".join(b.GREEK_PARAGRAPHS).encode("utf-8"))
    elif name == "prose_300.txt":
        p.write_text(b.prose_words(300), encoding="utf-8")
    elif name == "fake.pdf":
        p.write_bytes(b"This is plain text pretending to be a PDF file.\n" * 3)
    elif name == "truncated.pdf":
        full = builders.build_pdf(p.with_suffix(".full"), b.ENGLISH_PARAGRAPHS).read_bytes()
        p.write_bytes(full[: len(full) // 3])
    elif name == "corrupt.docx":
        good = builders.build_simple_docx(p.with_suffix(".tmp"), ["hello"]).read_bytes()
        p.write_bytes(good[:200] + b"\x00" * 300 + good[500:])
    elif name == "image.png":
        p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    else:
        raise KeyError(name)
