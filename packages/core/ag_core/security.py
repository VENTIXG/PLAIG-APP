"""Password hashing (Argon2id), opaque tokens and keyed hashes."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from functools import lru_cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from .config import get_settings
from .errors import ValidationFailed


@lru_cache
def _hasher() -> PasswordHasher:
    s = get_settings()
    return PasswordHasher(time_cost=s.argon2_time_cost, memory_cost=s.argon2_memory_kib,
                          parallelism=s.argon2_parallelism, type=Type.ID)


def hash_password(password: str) -> str:
    return _hasher().hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher().verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher().check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


@lru_cache
def dummy_hash() -> str:
    """Hash verified for unknown accounts so response timing does not reveal account existence."""
    return hash_password(secrets.token_urlsafe(16))


def validate_password_strength(password: str, *, email: str | None = None) -> None:
    s = get_settings()
    problems = []
    if len(password) < s.password_min_length:
        problems.append(f"must be at least {s.password_min_length} characters")
    if len(password) > 1024:
        problems.append("must be at most 1024 characters")
    if password.strip() != password:
        problems.append("must not start or end with whitespace")
    if email and password.lower() == email.lower():
        problems.append("must not equal the email address")
    if len(set(password)) < 5:
        problems.append("must contain at least 5 distinct characters")
    if problems:
        raise ValidationFailed("Password does not meet requirements", code="WEAK_PASSWORD",
                               details={"problems": problems})


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def keyed_hash(value: str, purpose: str) -> str:
    """HMAC-SHA256 of ``value`` under the server secret, domain-separated by ``purpose``."""
    key = get_settings().require_secret()
    return hmac.new(key, f"{purpose}\x00{value}".encode(), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
