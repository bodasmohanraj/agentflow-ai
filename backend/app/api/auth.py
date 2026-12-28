from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.core.config import settings
from backend.app.models.models import User
from backend.app.schemas.schemas import ChangePassword, UserCreate, UserResponse, Token
from backend.app.core.dependencies import get_current_user
from backend.app.core.rate_limit import limit_auth
from backend.app.core.security import (
    DUMMY_HASH,
    get_password_hash,
    password_needs_upgrade,
    verify_password,
    create_access_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def find_login_user(db: Session, email: str) -> User | None:
    # Preserve exact legacy addresses; do not choose between ambiguous old records.
    exact = db.query(User).filter(User.email == email).first()
    if exact:
        return exact
    matches = db.query(User).filter(func.lower(User.email) == email.lower()).limit(2).all()
    return matches[0] if len(matches) == 1 else None


def invalid_credentials() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Incorrect email or password",
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post("/register", response_model=UserResponse)
def register(
    user_in: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    limit_auth(request, "register")
    if settings.REGISTRATION_ENABLED is False or (
        settings.REGISTRATION_ENABLED is None and settings.ENVIRONMENT.lower() == "production"
    ):
        raise HTTPException(403, "Registration is closed. Contact the workspace owner.")
    if db.query(User).filter(func.lower(User.email) == user_in.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(
        email=user_in.email,
        hashed_password=get_password_hash(user_in.password.get_secret_value()),
        full_name=user_in.full_name,
        role="client",
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Email already registered") from exc
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    limit_auth(request, "login")
    if len(form_data.password) > 1024 or len(form_data.username) > 320:
        raise invalid_credentials()
    user = find_login_user(db, form_data.username.strip())
    if not user or not user.is_active:
        verify_password(form_data.password, DUMMY_HASH)
        raise invalid_credentials()
    if not verify_password(form_data.password, user.hashed_password):
        if password_needs_upgrade(user.hashed_password):
            verify_password(form_data.password, DUMMY_HASH)
        raise invalid_credentials()

    email, version, old_hash = user.email, user.token_version, user.hashed_password
    if password_needs_upgrade(old_hash):
        # Do not overwrite a password changed by a concurrent request.
        migrated = db.query(User).filter(
            User.id == user.id, User.hashed_password == old_hash, User.token_version == version,
        ).update({"hashed_password": get_password_hash(form_data.password)}, synchronize_session=False)
        if migrated != 1:
            db.rollback()
            raise invalid_credentials()
        db.commit()

    return {
        "access_token": create_access_token(email, version),
        "token_type": "bearer",
    }


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/change-password", response_model=Token)
def change_password(
    payload: ChangePassword,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    limit_auth(request, "change-password")
    if not verify_password(payload.current_password.get_secret_value(), current_user.hashed_password):
        raise invalid_credentials()
    new_password = payload.new_password.get_secret_value()
    if verify_password(new_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Choose a different password")
    email, version, old_hash = current_user.email, current_user.token_version, current_user.hashed_password
    changed = db.query(User).filter(
        User.id == current_user.id, User.token_version == version, User.hashed_password == old_hash,
    ).update({
        "hashed_password": get_password_hash(new_password), "token_version": version + 1,
    }, synchronize_session=False)
    if changed != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Account changed. Sign in again before retrying.")
    db.commit()
    return {
        "access_token": create_access_token(email, version + 1),
        "token_type": "bearer",
    }
