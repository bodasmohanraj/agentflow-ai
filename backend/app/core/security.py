"""Password hashing with backward-compatible login migration and versioned JWTs."""
import hashlib
import secrets
from datetime import timedelta
from typing import Optional

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type
from jose import JWTError, jwt

from backend.app.core.config import settings
from backend.app.core.time import utc_now

# Argon2id is the default for new and migrated accounts. Retain bcrypt
# verification for earlier local versions and salted SHA-256 for the old baseline.
ARGON2_PREFIX = "$argon2id$"
PASSWORD_HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)


def get_password_hash(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def password_needs_upgrade(hashed_password: str) -> bool:
    try:
        return not hashed_password.startswith(ARGON2_PREFIX) or PASSWORD_HASHER.check_needs_rehash(hashed_password)
    except (InvalidHashError, ValueError, TypeError, AttributeError):
        return True


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        if hashed_password.startswith(ARGON2_PREFIX):
            return PASSWORD_HASHER.verify(hashed_password, plain_password)
        if hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
            return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("ascii"))
        algorithm, salt, hash_value = hashed_password.split("$")
        if algorithm == "sha256":
            computed = hashlib.sha256((plain_password + salt).encode()).hexdigest()
            return secrets.compare_digest(computed, hash_value)
    except (VerificationError, InvalidHashError, ValueError, TypeError, AttributeError, UnicodeError):
        pass
    return False


def create_access_token(
    subject: str,
    token_version: int = 0,
    expires_delta: Optional[timedelta] = None,
) -> str:
    issued_at = utc_now()
    expire = issued_at + (
        expires_delta if expires_delta is not None
        else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    return jwt.encode(
        {"exp": expire, "iat": issued_at, "sub": subject, "ver": token_version},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def decode_access_token(token: str) -> tuple[str, int]:
    payload = jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],
        options={"require_exp": True, "require_iat": True, "require_sub": True},
    )
    subject, version = payload.get("sub"), payload.get("ver")
    if not isinstance(subject, str) or not subject or type(version) is not int or version < 0:
        raise JWTError("Invalid token claims")
    return subject, version


# Constant-work verification for unknown accounts; do not expose password hashes.
DUMMY_HASH = get_password_hash(secrets.token_urlsafe(32))
