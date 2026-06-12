"""OAuth2 access tokens for LTI Advantage service calls.

Implements the IMS Security Framework ``client_credentials`` grant with a signed
JWT client assertion: the tool signs an assertion with its private key and
exchanges it at the platform token endpoint for a bearer token scoped to the
requested AGS/NRPS scopes. Tokens are cached per (token endpoint, scope set)
until shortly before they expire.
"""

from __future__ import annotations

import secrets
import threading
import time

import httpx

from app.models.lti import LTIPlatform
from app.services.jwt_service import encode_tool_jwt

_CLIENT_ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"

# (token_url, client_id, scope_str) -> (access_token, expiry_epoch)
_token_cache: dict[tuple[str, str, str], tuple[str, float]] = {}
_cache_lock = threading.Lock()


async def get_access_token(*, platform: LTIPlatform, scopes: list[str]) -> str:
    if not platform.auth_token_url:
        raise ValueError(
            "Platform has no auth_token_url configured; cannot request an access token"
        )

    scope_str = " ".join(sorted(set(scopes)))
    cache_key = (platform.auth_token_url, platform.client_id, scope_str)
    now = time.time()

    with _cache_lock:
        cached = _token_cache.get(cache_key)
        if cached and cached[1] - 60 > now:
            return cached[0]

    assertion = encode_tool_jwt(
        {
            "iss": platform.client_id,
            "sub": platform.client_id,
            "aud": platform.audience or platform.auth_token_url,
            "iat": int(now),
            "exp": int(now) + 60,
            "jti": secrets.token_urlsafe(16),
        }
    )

    data = {
        "grant_type": "client_credentials",
        "client_assertion_type": _CLIENT_ASSERTION_TYPE,
        "client_assertion": assertion,
        "scope": scope_str,
    }

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(platform.auth_token_url, data=data)
        response.raise_for_status()
        body = response.json()

    access_token = body["access_token"]
    expires_in = int(body.get("expires_in", 3600))
    with _cache_lock:
        _token_cache[cache_key] = (access_token, now + expires_in)
    return access_token
