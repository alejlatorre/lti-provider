"""JWT signing & verification.

Two responsibilities:

* ``decode_platform_jwt`` – verify an inbound platform token (launch ``id_token``)
  against the platform's published JWKS, selecting the key by ``kid`` and caching
  the key set (both handled by ``PyJWKClient``).
* ``encode_tool_jwt`` – sign an outbound token with the tool's private key + ``kid``
  (used for the client_credentials assertion and Deep Linking responses).
"""

from __future__ import annotations

import threading
from typing import Any

import jwt
from jwt import PyJWKClient

from app.services.keys import key_manager

# Cache one PyJWKClient per JWKS URL so fetched keys are reused across requests.
_jwks_clients: dict[str, PyJWKClient] = {}
_jwks_lock = threading.Lock()


def _jwks_client(jwks_url: str) -> PyJWKClient:
    with _jwks_lock:
        client = _jwks_clients.get(jwks_url)
        if client is None:
            client = PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)
            _jwks_clients[jwks_url] = client
        return client


def decode_platform_jwt(
    token: str,
    *,
    jwks_url: str,
    issuer: str,
    audience: str,
    leeway: int = 30,
) -> dict[str, Any]:
    """Verify a platform-signed JWT and return its claims.

    Validates the RS256 signature against ``jwks_url`` (key chosen by ``kid``),
    the ``iss``/``aud`` claims, and ``exp``/``iat`` (both required). Raises a
    ``jwt.PyJWTError`` subclass on any failure.
    """
    signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        audience=audience,
        issuer=issuer,
        leeway=leeway,
        options={"require": ["exp", "iat"]},
    )


def encode_tool_jwt(
    payload: dict[str, Any], *, headers: dict[str, Any] | None = None
) -> str:
    """Sign a payload with the tool's private key, stamping the ``kid`` header."""
    merged_headers = {"kid": key_manager.kid}
    if headers:
        merged_headers.update(headers)
    return jwt.encode(
        payload,
        key_manager.private_pem,
        algorithm="RS256",
        headers=merged_headers,
    )
