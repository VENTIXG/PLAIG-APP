from __future__ import annotations

from ag_core.authz import Principal
from ag_core.services import auth as auth_service
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db, request_id
from ..presenters import me_out

router = APIRouter(prefix="/me", tags=["profile"])


@router.get("", response_model=schemas.MeOut)
def get_me(principal: Principal = Depends(current_principal)):
    return me_out(principal.user)


@router.patch("", response_model=schemas.MeOut)
def update_me(body: schemas.UpdateMeRequest, db: Session = Depends(get_db),
              principal: Principal = Depends(current_principal)):
    user = principal.user
    if body.display_name is not None and body.display_name.strip():
        user.display_name = body.display_name.strip()
    if body.preferred_language is not None:
        user.preferred_language = body.preferred_language
    db.add(user)
    db.commit()
    db.refresh(user)
    return me_out(user)


@router.post("/password", status_code=204, responses={401: {"model": schemas.ErrorResponse},
                                                       422: {"model": schemas.ErrorResponse}})
def change_password(body: schemas.ChangePasswordRequest, request: Request, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)):
    auth_service.change_password(db, principal, body.current_password, body.new_password,
                                 request_id=request_id(request))
    return Response(status_code=204)
