from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.core.security import create_access_token
from app.db.base import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, TokenResponse, UserPublic
from app.services.auth_service import authenticate

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    user = authenticate(db, payload.username, payload.password)
    if user is None:
        audit.record(
            db,
            event_type=audit.EVENT_LOGIN_FAILURE,
            entity_type="user",
            entity_id=payload.username,
            meta={"reason": "invalid_credentials"},
            request=request,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    token, expires_in = create_access_token(user.id)
    audit.record(
        db,
        event_type=audit.EVENT_LOGIN,
        user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserPublic.model_validate(user),
    )


@router.get("/me", response_model=UserPublic)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user
