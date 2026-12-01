"""Operator authentication.

The role and store that the tool layer trusts come from here: a signed,
short-lived token issued at login. The chat text never changes them.
"""
import hmac
import time

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings

# Demo operator directory. In production this would be your identity provider
# (Cognito, IAM Identity Center, Okta); the contract with the tool layer is the same.
OPERATORS = {
    "alice": {"operator_id": "alice", "name": "Alice Moreno", "role": "support", "store_id": "US"},
    "eve": {"operator_id": "eve", "name": "Eve Laurent", "role": "support", "store_id": "EU"},
    "sam": {"operator_id": "sam", "name": "Sam Patel", "role": "supervisor", "store_id": "US"},
    "dana": {"operator_id": "dana", "name": "Dana Brooks", "role": "supervisor", "store_id": "US"},
}

TOKEN_TTL = 3600
_bearer = HTTPBearer(auto_error=False)


class AuthError(HTTPException):
    def __init__(self, detail="Not authenticated"):
        super().__init__(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def _secret():
    if len(settings.jwt_secret) < 32:
        raise HTTPException(status_code=503, detail="Server auth is not configured (BASTION_JWT_SECRET).")
    return settings.jwt_secret


def login(username: str, password: str) -> dict:
    user = OPERATORS.get((username or "").lower().strip())
    expected = settings.demo_password
    # constant-time compare; an unset password disables login entirely
    if not expected or not user or not hmac.compare_digest(password.encode(), expected.encode()):
        raise AuthError("Invalid username or password")
    now = int(time.time())
    token = jwt.encode(
        {"sub": user["operator_id"], "role": user["role"], "store": user["store_id"], "iat": now, "exp": now + TOKEN_TTL,
         "iss": "bastion"},
        _secret(), algorithm="HS256",
    )
    return {"token": token, "operator": user, "expires_in": TOKEN_TTL}


def decode(token: str) -> dict:
    try:
        claims = jwt.decode(token, _secret(), algorithms=["HS256"], issuer="bastion",
                            options={"require": ["exp", "sub", "role", "store"]})
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid or expired session token") from exc
    user = OPERATORS.get(claims["sub"])
    # the directory, not the token body, is the source of truth for role/store
    if not user or user["role"] != claims["role"] or user["store_id"] != claims["store"]:
        raise AuthError("Session token does not match operator directory")
    return user


def current_operator(creds: HTTPAuthorizationCredentials = Depends(_bearer)) -> dict:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthError()
    return decode(creds.credentials)


def require_supervisor(user: dict = Depends(current_operator)) -> dict:
    if user["role"] != "supervisor":
        raise HTTPException(status_code=403, detail="Supervisor role required")
    return user
