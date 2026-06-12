"""Tool session tokens.

After a successful launch the tool mints a short-lived HS256 token that carries
the launch id (and a little display data) to the tool's own UI and service
endpoints. Passing a token — instead of relying on a cross-site cookie — keeps
the tool working inside the LMS iframe where third-party cookies are blocked.
"""

from __future__ import annotations

import time
from typing import Any

import jwt

from app.config import settings

_ALGORITHM = "HS256"
DEFAULT_TTL_SECONDS = 3600


def encode_session(
    payload: dict[str, Any], ttl_seconds: int = DEFAULT_TTL_SECONDS
) -> str:
    now = int(time.time())
    body = {**payload, "iat": now, "exp": now + ttl_seconds}
    return jwt.encode(body, settings.SECRET_KEY, algorithm=_ALGORITHM)


def decode_session(token: str) -> dict[str, Any]:
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[_ALGORITHM])
