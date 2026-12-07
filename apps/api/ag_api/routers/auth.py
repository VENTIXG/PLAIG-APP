from __future__ import annotations

from ag_core.authz import Principal
from ag_core.config import get_settings
from ag_core.services import auth as auth_service
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import client_ip, current_principal, get_db, request_id
from ..presenters import me_out, session_expiry

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookies(response: Response, token: str, csrf: str) -> None:
    s = get_settings()
    max_age = s.session_absolute_hours * 3600
    response.set_cookie(s.session_cookie_name, token, max_age=max_age, httponly=True, secure=s.cookie_secure,
                        samesite=s.cookie_samesite, path="/")
    # readable by the web client, which echoes it in the X-CSRF-Token header
    response.set_cookie(s.csrf_cookie_name, csrf, max_age=max_age, httponly=False, secure=s.cookie_secure,
                        samesite=s.cookie_samesite, path="/")


def _clear_cookies(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.session_cookie_name, path="/")
    response.delete_cookie(s.csrf_cookie_name, path="/")


@router.post("/login", response_model=schemas.LoginResponse,
             responses={401: {"model": schemas.ErrorResponse}, 429: {"model": schemas.ErrorResponse}})
def login(body: schemas.LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    result = auth_service.login(db, body.email, body.password, ip=client_ip(request),
                                user_agent=request.headers.get("user-agent"), request_id=request_id(request))
    _set_cookies(response, result.session_token, result.csrf_token)
    db.refresh(result.user)
    return {**me_out(result.user), "csrf_token": result.csrf_token, "session_expires_at": result.session.expires_at}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db),
           principal: Principal = Depends(current_principal)):
    auth_service.logout(db, principal, request_id=request_id(request))
    _clear_cookies(response)
    response.status_code = 204
    return response


@router.get("/session", response_model=schemas.SessionOut)
def session(db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return {**me_out(principal.user), "session_expires_at": session_expiry(db, principal.session_id)}
