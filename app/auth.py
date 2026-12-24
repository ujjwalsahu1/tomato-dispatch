from typing import Annotated
import time
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from . import config as cfg

bearer = HTTPBearer(auto_error=False)


def fail(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def check(actor, roles, owner=None):
    if actor["role"] not in roles or (owner is not None and actor["sub"] != owner):
        fail(403, "forbidden", "Access denied")


def token(subject, role):
    now = int(time.time())
    return jwt.encode({"sub": subject, "role": role, "iat": now, "exp": now + 86400,
                       "iss": "tomato", "aud": "tomato-api"}, cfg.JWT_SECRET, algorithm="HS256")


def authenticate(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if creds:
        try:
            return jwt.decode(creds.credentials, cfg.JWT_SECRET, algorithms=["HS256"],
                              audience="tomato-api", issuer="tomato",
                              options={"require": ["exp", "iat", "sub", "role"]})
        except jwt.InvalidTokenError:
            pass
    fail(401, "unauthorized", "A valid bearer token is required")


User = Annotated[dict, Depends(authenticate)]
