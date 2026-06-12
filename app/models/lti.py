"""Database models for the LTI 1.3 provider.

A multi-tenant registry plus a record of every launch:

* ``LTIPlatform``    – a registered LMS platform / tenant
* ``LTIDeployment``  – a deployment_id belonging to a platform
* ``LTILoginState``  – one-time OIDC ``state``/``nonce`` store
* ``LTILaunch``      – a persisted launch event
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """Naive UTC timestamp (kept naive so comparisons don't mix tz-aware/naive)."""
    return datetime.now(UTC).replace(tzinfo=None)


class LTIPlatform(SQLModel, table=True):
    """A registered LMS platform / tenant.

    Resolved during OIDC login and launch by ``(issuer, client_id)``.
    """

    __tablename__ = "lti_platforms"
    __table_args__ = (
        UniqueConstraint("issuer", "client_id", name="uq_platform_issuer_client"),
    )

    id: int | None = Field(default=None, primary_key=True)
    issuer: str = Field(index=True)  # iss
    client_id: str = Field(index=True)  # aud / client_id assigned by the platform
    name: str | None = None
    auth_login_url: str  # platform OIDC authorization endpoint
    auth_token_url: str = ""  # platform OAuth2 token endpoint (AGS / NRPS)
    jwks_url: str  # platform public JWKS endpoint
    audience: str | None = None  # token endpoint audience override
    created_at: datetime = Field(default_factory=utcnow)


class LTIDeployment(SQLModel, table=True):
    """A ``deployment_id`` belonging to a platform (one platform → many deployments)."""

    __tablename__ = "lti_deployments"
    __table_args__ = (
        UniqueConstraint(
            "platform_id", "deployment_id", name="uq_deployment_platform_dep"
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    platform_id: int = Field(foreign_key="lti_platforms.id", index=True)
    deployment_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=utcnow)


class LTILoginState(SQLModel, table=True):
    """One-time-use OIDC ``state``/``nonce`` pair created at login, consumed at launch.

    Replaces the unused ``LTINonce`` table: a launch can only succeed once per
    state, which prevents both CSRF (forged state) and id_token replay.
    """

    __tablename__ = "lti_login_states"

    id: int | None = Field(default=None, primary_key=True)
    state: str = Field(index=True, unique=True)
    nonce: str
    issuer: str
    client_id: str
    deployment_id: str | None = None
    consumed: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime

    @classmethod
    def issue(
        cls,
        *,
        state: str,
        nonce: str,
        issuer: str,
        client_id: str,
        deployment_id: str | None,
        ttl_seconds: int,
    ) -> "LTILoginState":
        return cls(
            state=state,
            nonce=nonce,
            issuer=issuer,
            client_id=client_id,
            deployment_id=deployment_id,
            expires_at=utcnow() + timedelta(seconds=ttl_seconds),
        )

    @property
    def is_expired(self) -> bool:
        return self.expires_at < utcnow()


class LTILaunch(SQLModel, table=True):
    """A persisted launch event — one row per successful tool launch."""

    __tablename__ = "lti_launches"

    id: int | None = Field(default=None, primary_key=True)
    platform_id: int | None = Field(
        default=None, foreign_key="lti_platforms.id", index=True
    )
    issuer: str
    client_id: str
    deployment_id: str
    message_type: str
    version: str | None = None
    sub: str | None = None
    nonce: str | None = None

    # User
    name: str | None = None
    email: str | None = None
    roles: str | None = None  # raw, comma-joined
    role: str | None = None  # normalized course role

    # Context / resource
    context_id: str | None = None
    context_title: str | None = None
    resource_link_id: str | None = None

    # LTI Advantage service endpoints captured from the launch
    ags_lineitems: str | None = None
    ags_scopes: str | None = None  # space-joined available AGS scopes
    nrps_url: str | None = None

    created_at: datetime = Field(default_factory=utcnow)
