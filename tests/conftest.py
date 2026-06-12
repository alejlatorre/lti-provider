"""Test environment bootstrap.

Sets the minimal env vars `app.config.Settings` requires and injects a generated
RSA key (so importing `app.services.keys` never writes a key file into the repo),
all *before* any `app.*` module is imported.
"""

import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/test"
)
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("TOOL_URL", "https://tool.example.com")

if not os.environ.get("LTI_PRIVATE_KEY"):
    _key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    os.environ["LTI_PRIVATE_KEY"] = _key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
