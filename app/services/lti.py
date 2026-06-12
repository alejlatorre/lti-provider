"""Core LTI 1.3 provider service: OIDC login + resource launch.

    login   → resolve platform, mint one-time state+nonce, redirect to platform
    launch  → consume state, verify id_token signature, check nonce / deployment,
              parse claims, persist the launch
"""

from __future__ import annotations

import secrets
from typing import Any
from urllib.parse import urlencode

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config import settings
from app.constants import (
    LTI_VERSION,
    SUPPORTED_MESSAGE_TYPES,
    Claim,
    MessageType,
    normalize_role,
)
from app.models.lti import LTIDeployment, LTILaunch, LTILoginState, LTIPlatform
from app.services.jwt_service import decode_platform_jwt


# --------------------------------------------------------------------------- #
# Parsed launch message
# --------------------------------------------------------------------------- #
class LTILaunchMessage(BaseModel):
    """Structured view of a validated launch ``id_token``."""

    issuer: str
    client_id: str
    deployment_id: str
    message_type: str
    version: str
    sub: str | None = None
    nonce: str | None = None
    target_link_uri: str | None = None

    # User (standard OIDC claims)
    name: str | None = None
    given_name: str | None = None
    family_name: str | None = None
    email: str | None = None
    picture: str | None = None
    raw_roles: list[str] = Field(default_factory=list)

    # Context / resource / platform
    context: dict[str, Any] = Field(default_factory=dict)
    resource_link: dict[str, Any] = Field(default_factory=dict)
    tool_platform: dict[str, Any] = Field(default_factory=dict)
    launch_presentation: dict[str, Any] = Field(default_factory=dict)
    custom: dict[str, Any] = Field(default_factory=dict)

    # LTI Advantage service endpoints
    ags: dict[str, Any] = Field(default_factory=dict)
    nrps: dict[str, Any] = Field(default_factory=dict)
    deep_linking_settings: dict[str, Any] = Field(default_factory=dict)

    @property
    def role(self) -> str:
        return normalize_role(self.raw_roles)

    @property
    def is_deep_linking(self) -> bool:
        return self.message_type == MessageType.DEEP_LINKING_REQUEST

    @property
    def nrps_url(self) -> str | None:
        return self.nrps.get("context_memberships_url")

    @property
    def ags_lineitems(self) -> str | None:
        return self.ags.get("lineitems")

    @property
    def ags_scopes(self) -> list[str]:
        return self.ags.get("scope", []) or []


def parse_claims(claims: dict[str, Any]) -> LTILaunchMessage:
    """Map a decoded ``id_token`` into an :class:`LTILaunchMessage`."""

    def claim(name: str, default: Any = None) -> Any:
        return claims.get(name, default)

    roles = claim(Claim.ROLES, []) or []
    if isinstance(roles, str):
        roles = [r for r in roles.split(",") if r]

    return LTILaunchMessage(
        issuer=claim("iss"),
        client_id=_first_audience(claim("aud")),
        deployment_id=claim(Claim.DEPLOYMENT_ID, ""),
        message_type=claim(Claim.MESSAGE_TYPE, ""),
        version=claim(Claim.VERSION, ""),
        sub=claim("sub"),
        nonce=claim("nonce"),
        target_link_uri=claim(Claim.TARGET_LINK_URI),
        name=claim("name"),
        given_name=claim("given_name"),
        family_name=claim("family_name"),
        email=(claim("email") or "").lower() or None,
        picture=claim("picture"),
        raw_roles=roles,
        context=claim(Claim.CONTEXT, {}) or {},
        resource_link=claim(Claim.RESOURCE_LINK, {}) or {},
        tool_platform=claim(Claim.TOOL_PLATFORM, {}) or {},
        launch_presentation=claim(Claim.LAUNCH_PRESENTATION, {}) or {},
        custom=claim(Claim.CUSTOM, {}) or {},
        ags=claim(Claim.AGS_ENDPOINT, {}) or {},
        nrps=claim(Claim.NRPS, {}) or {},
        deep_linking_settings=claim(Claim.DL_SETTINGS, {}) or {},
    )


def _first_audience(aud: Any) -> str:
    """``aud`` may be a string or a list; the tool's client_id is the primary one."""
    if isinstance(aud, list):
        return aud[0] if aud else ""
    return aud or ""


# --------------------------------------------------------------------------- #
# Service
# --------------------------------------------------------------------------- #
class LTIService:
    # -------------------------------------------------------------- login -- #
    async def oidc_login(self, db: AsyncSession, params: dict[str, Any]) -> str:
        """Validate the OIDC third-party login request and build the redirect URL."""
        issuer = _require(params, "iss")
        client_id = params.get("client_id")
        login_hint = _require(params, "login_hint")

        platform = await self.resolve_platform(db, issuer, client_id)

        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        login_state = LTILoginState.issue(
            state=state,
            nonce=nonce,
            issuer=platform.issuer,
            client_id=platform.client_id,
            deployment_id=params.get("lti_deployment_id"),
            ttl_seconds=settings.LOGIN_STATE_TTL_SECONDS,
        )
        db.add(login_state)
        await db.commit()

        redirect_uri = params.get("target_link_uri") or settings.launch_url
        auth_params = {
            "scope": "openid",
            "response_type": "id_token",
            "response_mode": "form_post",
            "prompt": "none",
            "client_id": platform.client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "nonce": nonce,
            "login_hint": login_hint,
        }
        if params.get("lti_message_hint"):
            auth_params["lti_message_hint"] = params["lti_message_hint"]
        if params.get("lti_deployment_id"):
            auth_params["lti_deployment_id"] = params["lti_deployment_id"]

        return f"{platform.auth_login_url}?{urlencode(auth_params)}"

    # ------------------------------------------------------------- launch -- #
    async def validate_launch(
        self, db: AsyncSession, form: dict[str, Any]
    ) -> tuple[LTILaunchMessage, LTIPlatform, LTILaunch]:
        """Validate an inbound launch and return the parsed message + persisted record."""
        state = form.get("state")
        id_token = form.get("id_token")
        if not state:
            raise HTTPException(status_code=400, detail="Missing state parameter")
        if not id_token:
            raise HTTPException(status_code=400, detail="Missing id_token")

        login_state = await self._consume_state(db, state)
        platform = await self.resolve_platform(
            db, login_state.issuer, login_state.client_id
        )

        # Verify signature (against the platform JWKS), iss, aud, exp, iat.
        try:
            claims = decode_platform_jwt(
                id_token,
                jwks_url=platform.jwks_url,
                issuer=platform.issuer,
                audience=platform.client_id,
            )
        except Exception as error:  # jwt.PyJWTError and friends
            raise HTTPException(status_code=401, detail=f"Invalid id_token: {error}")

        # Nonce must match the one bound to this state (replay protection).
        if claims.get("nonce") != login_state.nonce:
            raise HTTPException(status_code=401, detail="Invalid nonce")

        # If azp is present it must equal our client_id.
        azp = claims.get("azp")
        if azp and azp != platform.client_id:
            raise HTTPException(status_code=401, detail="Invalid azp")

        message = parse_claims(claims)

        if message.version != LTI_VERSION:
            raise HTTPException(
                status_code=401, detail=f"Unsupported LTI version: {message.version}"
            )
        if message.message_type not in SUPPORTED_MESSAGE_TYPES:
            raise HTTPException(
                status_code=401,
                detail=f"Unsupported message type: {message.message_type}",
            )

        await self._validate_deployment(db, platform, message.deployment_id)

        launch = await self._persist_launch(db, platform, message)
        return message, platform, launch

    # --------------------------------------------------------- platforms -- #
    async def resolve_platform(
        self, db: AsyncSession, issuer: str | None, client_id: str | None
    ) -> LTIPlatform:
        statement = select(LTIPlatform).where(LTIPlatform.issuer == issuer)
        if client_id:
            statement = statement.where(LTIPlatform.client_id == client_id)
        result = await db.exec(statement)
        platform: LTIPlatform | None = result.first()
        if not platform:
            raise HTTPException(
                status_code=400,
                detail=f"Unregistered platform (iss={issuer}, client_id={client_id})",
            )
        return platform

    async def _validate_deployment(
        self, db: AsyncSession, platform: LTIPlatform, deployment_id: str
    ) -> None:
        if not deployment_id:
            raise HTTPException(status_code=401, detail="Missing deployment_id")
        result = await db.exec(
            select(LTIDeployment).where(
                LTIDeployment.platform_id == platform.id,
                LTIDeployment.deployment_id == deployment_id,
            )
        )
        if not result.first():
            raise HTTPException(
                status_code=401,
                detail=f"Unregistered deployment_id: {deployment_id}",
            )

    # ------------------------------------------------------------ helpers -- #
    async def _consume_state(self, db: AsyncSession, state: str) -> LTILoginState:
        result = await db.exec(
            select(LTILoginState).where(LTILoginState.state == state)
        )
        login_state: LTILoginState | None = result.first()
        if not login_state:
            raise HTTPException(status_code=401, detail="Invalid or unknown state")
        if login_state.consumed:
            raise HTTPException(status_code=401, detail="State already used")
        if login_state.is_expired:
            raise HTTPException(status_code=401, detail="State expired")
        login_state.consumed = True
        db.add(login_state)
        await db.commit()
        return login_state

    async def _persist_launch(
        self, db: AsyncSession, platform: LTIPlatform, message: LTILaunchMessage
    ) -> LTILaunch:
        launch = LTILaunch(
            platform_id=platform.id,
            issuer=message.issuer,
            client_id=message.client_id,
            deployment_id=message.deployment_id,
            message_type=message.message_type,
            version=message.version,
            sub=message.sub,
            nonce=message.nonce,
            name=message.name,
            email=message.email,
            roles=",".join(message.raw_roles) if message.raw_roles else None,
            role=message.role,
            context_id=message.context.get("id"),
            context_title=message.context.get("title"),
            resource_link_id=message.resource_link.get("id"),
            ags_lineitems=message.ags_lineitems,
            ags_scopes=" ".join(message.ags_scopes) if message.ags_scopes else None,
            nrps_url=message.nrps_url,
        )
        db.add(launch)
        await db.commit()
        await db.refresh(launch)
        return launch


def _require(params: dict[str, Any], key: str) -> Any:
    value = params.get(key)
    if not value:
        raise HTTPException(
            status_code=400, detail=f"Missing required parameter: {key}"
        )
    return value


# --------------------------------------------------------------------------- #
# Seeding (single-tenant convenience)
# --------------------------------------------------------------------------- #
async def ensure_seed_platform(db: AsyncSession) -> LTIPlatform | None:
    """Upsert a platform + deployment from the ``LTI_*`` env vars, if provided.

    Lets an existing single-tenant ``.env`` keep working; multi-tenant setups can
    instead insert ``LTIPlatform`` / ``LTIDeployment`` rows directly.
    """
    if not (settings.LTI_ISSUER and settings.LTI_CLIENT_ID):
        return None
    if not (settings.LTI_AUTH_LOGIN_URL and settings.LTI_JWK_URL):
        return None

    result = await db.exec(
        select(LTIPlatform).where(
            LTIPlatform.issuer == settings.LTI_ISSUER,
            LTIPlatform.client_id == settings.LTI_CLIENT_ID,
        )
    )
    platform = result.first()
    if platform is None:
        platform = LTIPlatform(
            issuer=settings.LTI_ISSUER,
            client_id=settings.LTI_CLIENT_ID,
            name=settings.LTI_PLATFORM_NAME or None,
            auth_login_url=settings.LTI_AUTH_LOGIN_URL,
            auth_token_url=settings.LTI_AUTH_TOKEN_URL,
            jwks_url=settings.LTI_JWK_URL,
        )
        db.add(platform)
        await db.commit()
        await db.refresh(platform)
    else:
        platform.name = settings.LTI_PLATFORM_NAME or platform.name
        platform.auth_login_url = settings.LTI_AUTH_LOGIN_URL
        platform.auth_token_url = settings.LTI_AUTH_TOKEN_URL
        platform.jwks_url = settings.LTI_JWK_URL
        db.add(platform)
        await db.commit()

    if settings.LTI_DEPLOYMENT_ID:
        dep_result = await db.exec(
            select(LTIDeployment).where(
                LTIDeployment.platform_id == platform.id,
                LTIDeployment.deployment_id == settings.LTI_DEPLOYMENT_ID,
            )
        )
        if not dep_result.first():
            db.add(
                LTIDeployment(
                    platform_id=platform.id,
                    deployment_id=settings.LTI_DEPLOYMENT_ID,
                )
            )
            await db.commit()

    return platform
