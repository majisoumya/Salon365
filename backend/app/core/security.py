"""Security Primitives: Argon2id Hashing, JWT Tokens, and Secure Session Rotation."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings
from app.core.errors import AppException

# Argon2id password hashing context
pwd_context = CryptContext(
    schemes=["argon2"],
    deprecated="auto",
    argon2__type="ID",
    argon2__memory_cost=65536,
    argon2__time_cost=3,
    argon2__parallelism=4,
)


def hash_password(password: str) -> str:
    """Hashes a plaintext password using Argon2id."""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plaintext password against an Argon2id hash."""
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(
    subject: str,
    org_id: str,
    roles: list,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Generates a short-lived signed JWT access token (default 15 minutes)."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_TTL_MINUTES)

    claims = {
        "sub": str(subject),
        "org": str(org_id),
        "typ": "staff",
        "roles": roles,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    encoded_jwt = jwt.encode(
        claims, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM
    )
    return encoded_jwt


def decode_access_token(token: str) -> Dict[str, Any]:
    """Decodes and validates a JWT access token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
        if payload.get("typ") != "staff":
            raise AppException(
                code="INVALID_TOKEN",
                message="Token is not valid for staff authentication.",
                status_code=401,
            )
        return payload
    except JWTError:
        raise AppException(
            code="INVALID_TOKEN",
            message="Access token is invalid or expired.",
            status_code=401,
        )


def generate_refresh_token() -> str:
    """Generates an opaque, cryptographically secure 48-byte random refresh token."""
    return secrets.token_urlsafe(48)


def create_customer_access_token(
    customer_id: str,
    org_id: str,
    phone_e164: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Generates a customer-scoped JWT access token (`typ='customer'`), strictly isolated from staff tokens."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(hours=24))
    claims = {
        "sub": str(customer_id),
        "org": str(org_id),
        "phone": phone_e164,
        "typ": "customer",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_customer_access_token(token: str) -> Dict[str, Any]:
    """Decodes and validates a customer-scoped JWT access token (`typ='customer'`)."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
        if payload.get("typ") != "customer":
            raise AppException(
                code="INVALID_TOKEN",
                message="Token is not valid for customer authentication.",
                status_code=401,
            )
        return payload
    except JWTError:
        raise AppException(
            code="INVALID_TOKEN",
            message="Customer session is invalid or expired.",
            status_code=401,
        )


def hash_token(token: str) -> str:
    """Produces SHA-256 hash of a raw token for tamper-proof database storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
