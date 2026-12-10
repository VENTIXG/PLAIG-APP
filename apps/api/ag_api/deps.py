"""Request-scoped dependencies: DB session, authentication, CSRF, client info."""

from __future__ import annotations

from collections.abc import Iterator

from ag_core import ratelimit
from ag_core.authz import Principal
from ag_core.config import get_settings
from ag_core.db import SessionLocal
from ag_core.services import auth as auth_service
from fastapi import Depends, Request
from sqlalchemy.orm import Session

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def client_ip(request: Request) -> str | None:
    # Behind a reverse proxy, configure uvicorn --forwarded-allow-ips so request.client is correct.
    return request.client.host if request.client else None


def request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    token = request.cookies.get(get_settings().session_cookie_name)
    principal = auth_service.authenticate(db, token)
    if request.method not in SAFE_METHODS:
        auth_service.verify_csrf(db, principal, request.headers.get("x-csrf-token"))
    request.state.principal_id = str(principal.id)
    ratelimit.hit(str(principal.id), request.method, request.url.path)
    return principal
