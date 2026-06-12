"""Tool signing-key management.

Loads (or generates once and persists) the tool's RSA keypair and exposes the
public JWK set. The key is *stable* across restarts so the published JWKS keeps
verifying the tokens the tool signs.
"""

from __future__ import annotations

import hashlib
import json
import os
from functools import cached_property
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from jwt.utils import base64url_encode, to_base64url_uint

from app.config import settings


class KeyManager:
    def __init__(self) -> None:
        self._private_key: RSAPrivateKey = self._load_or_create()

    # ------------------------------------------------------------------ #
    # Loading / generation
    # ------------------------------------------------------------------ #
    def _load_or_create(self) -> RSAPrivateKey:
        if settings.LTI_PRIVATE_KEY.strip():
            return serialization.load_pem_private_key(
                settings.LTI_PRIVATE_KEY.encode(), password=None
            )  # type: ignore[return-value]

        path = settings.LTI_PRIVATE_KEY_PATH
        if path and os.path.exists(path):
            with open(path, "rb") as fh:
                return serialization.load_pem_private_key(fh.read(), password=None)  # type: ignore[return-value]

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        if path:
            directory = os.path.dirname(path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(
                    key.private_bytes(
                        encoding=serialization.Encoding.PEM,
                        format=serialization.PrivateFormat.PKCS8,
                        encryption_algorithm=serialization.NoEncryption(),
                    )
                )
        return key

    # ------------------------------------------------------------------ #
    # Accessors
    # ------------------------------------------------------------------ #
    @property
    def private_key(self) -> RSAPrivateKey:
        return self._private_key

    @cached_property
    def private_pem(self) -> str:
        return self._private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode()

    @cached_property
    def _n(self) -> str:
        numbers = self._private_key.public_key().public_numbers()
        return to_base64url_uint(numbers.n).decode()

    @cached_property
    def _e(self) -> str:
        numbers = self._private_key.public_key().public_numbers()
        return to_base64url_uint(numbers.e).decode()

    @cached_property
    def kid(self) -> str:
        if settings.LTI_KID.strip():
            return settings.LTI_KID.strip()
        # RFC 7638 JWK thumbprint — stable, derived purely from the public key.
        canonical = json.dumps(
            {"e": self._e, "kty": "RSA", "n": self._n},
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
        return base64url_encode(hashlib.sha256(canonical).digest()).decode()

    @property
    def public_jwk(self) -> dict[str, Any]:
        return {
            "kty": "RSA",
            "alg": "RS256",
            "use": "sig",
            "kid": self.kid,
            "n": self._n,
            "e": self._e,
        }

    @property
    def jwks(self) -> dict[str, Any]:
        return {"keys": [self.public_jwk]}


key_manager = KeyManager()
