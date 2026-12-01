"""SSO/LDAP authentication client integration."""

from datetime import datetime, timedelta
from typing import Optional

from jose import jwt, JWTError
from loguru import logger

from app.config import settings


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.JWT_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def verify_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        return payload
    except JWTError as e:
        logger.warning(f"Token verification failed: {e}")
        return None


def validate_sso_token(sso_token: str) -> Optional[dict]:
    """Validate token against external SSO endpoint.

    Returns user info dict or None.
    In production, call the SSO provider's introspection endpoint.
    """
    if not settings.SSO_ENABLED:
        return {"user_id": "dev_user", "username": "开发者", "roles": ["admin"]}

    logger.warning("SSO validation not implemented, using placeholder")
    return None


def authenticate_user(username: str, password: str) -> Optional[dict]:
    """Basic username/password authentication (fallback when SSO is off)."""
    if not settings.SSO_ENABLED:
        return {
            "user_id": username,
            "username": username,
            "roles": ["analyst"],
        }
    return None
