"""Auth basics (Module 3): API keys for service-to-service, JWT for users, simple rate limiting."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Header, HTTPException, Request, status

from lsk_ops.config import get_settings

ROLES = {"clerk", "analyst", "finance", "service_desk", "admin"}


def create_token(user: str, role: str, minutes: int = 60) -> str:
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}")
    settings = get_settings()
    claims = {"sub": user, "role": role, "exp": datetime.now(UTC) + timedelta(minutes=minutes)}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"invalid token: {exc}") from exc


class _RateLimiter:
    """In-memory sliding window. Per instance; use Redis or API Gateway quotas at scale."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "rate limit exceeded")
        hits.append(now)


rate_limiter = _RateLimiter()


def require_auth(
    request: Request,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict:
    """Accept either an API key (machine) or a Bearer JWT (human user)."""
    settings = get_settings()
    identity: dict
    if x_api_key is not None:
        if x_api_key != settings.api_key:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid API key")
        identity = {"sub": "service", "role": "admin"}
    elif authorization and authorization.lower().startswith("bearer "):
        identity = decode_token(authorization.split(" ", 1)[1])
    else:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing X-API-Key or Bearer token")
    rate_limiter.check(identity["sub"], settings.rate_limit_per_minute)
    request.state.identity = identity
    return identity
