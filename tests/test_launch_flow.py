"""Integration test for the login → launch state machine against a real DB.

Uses an in-memory SQLite database and stubs only the external boundary
(`decode_platform_jwt`, which would otherwise fetch the platform JWKS over
HTTP). Everything else — state issuance/consumption, nonce binding, deployment
validation, claim parsing and launch persistence — runs for real.
"""

import asyncio
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.constants import LTI_VERSION, Claim, MessageType, Role
from app.models.lti import LTIDeployment, LTILaunch, LTILoginState, LTIPlatform

ISSUER = "https://canvas.test"
CLIENT_ID = "client-xyz"
DEPLOYMENT_ID = "dep-1"


def _claims(nonce: str, *, deployment_id: str = DEPLOYMENT_ID) -> dict:
    return {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "user-7",
        "nonce": nonce,
        "name": "Grace Hopper",
        "email": "grace@navy.mil",
        Claim.MESSAGE_TYPE: MessageType.RESOURCE_LINK_REQUEST,
        Claim.VERSION: LTI_VERSION,
        Claim.DEPLOYMENT_ID: deployment_id,
        Claim.ROLES: ["http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"],
        Claim.CONTEXT: {"id": "c-1", "title": "Compilers"},
        Claim.RESOURCE_LINK: {"id": "rl-9"},
        Claim.NRPS: {"context_memberships_url": "https://canvas.test/nrps"},
        Claim.AGS_ENDPOINT: {
            "lineitems": "https://canvas.test/lineitems",
            "scope": ["https://purl.imsglobal.org/spec/lti-ags/scope/score"],
        },
    }


async def _seed(session: AsyncSession) -> LTIPlatform:
    platform = LTIPlatform(
        issuer=ISSUER,
        client_id=CLIENT_ID,
        auth_login_url=f"{ISSUER}/api/lti/authorize_redirect",
        auth_token_url=f"{ISSUER}/login/oauth2/token",
        jwks_url=f"{ISSUER}/api/lti/security/jwks",
    )
    session.add(platform)
    await session.commit()
    await session.refresh(platform)
    session.add(LTIDeployment(platform_id=platform.id, deployment_id=DEPLOYMENT_ID))
    await session.commit()
    return platform


async def _scenario(monkeypatch) -> None:
    from fastapi import HTTPException

    import app.services.lti as lti_module
    from app.services.lti import LTIService

    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    service = LTIService()

    # The decoded claims the stubbed verifier returns; mutated per sub-case.
    box: dict = {"claims": _claims("placeholder")}
    monkeypatch.setattr(
        lti_module, "decode_platform_jwt", lambda *a, **k: box["claims"]
    )

    async with session_factory() as session:
        await _seed(session)

        # 1) OIDC login issues a one-time state + nonce and builds the redirect.
        login_params = {
            "iss": ISSUER,
            "client_id": CLIENT_ID,
            "login_hint": "lh-1",
            "lti_message_hint": "mh-1",
            "target_link_uri": "https://tool.example.com/lti/launch",
        }
        redirect = await service.oidc_login(session, login_params)
        query = parse_qs(urlparse(redirect).query)
        assert query["client_id"] == [CLIENT_ID]
        assert query["response_mode"] == ["form_post"]
        state = query["state"][0]
        nonce = query["nonce"][0]

        stored = (
            await session.exec(
                select(LTILoginState).where(LTILoginState.state == state)
            )
        ).first()
        assert stored is not None and stored.consumed is False

        # 2) Launch with a matching nonce succeeds and persists the launch.
        box["claims"] = _claims(nonce)
        message, platform, launch = await service.validate_launch(
            session, {"state": state, "id_token": "stub"}
        )
        assert message.role == Role.INSTRUCTOR
        assert message.email == "grace@navy.mil"
        assert launch.id is not None
        assert launch.nrps_url == "https://canvas.test/nrps"
        assert launch.ags_lineitems == "https://canvas.test/lineitems"

        persisted = await session.get(LTILaunch, launch.id)
        assert persisted is not None and persisted.role == Role.INSTRUCTOR

        # 3) Replaying the same state is rejected (one-time use).
        with pytest.raises(HTTPException) as exc:
            await service.validate_launch(session, {"state": state, "id_token": "stub"})
        assert exc.value.status_code == 401
        assert "already used" in exc.value.detail

        # 4) A mismatched nonce is rejected.
        redirect = await service.oidc_login(session, login_params)
        state2 = parse_qs(urlparse(redirect).query)["state"][0]
        box["claims"] = _claims("a-different-nonce")
        with pytest.raises(HTTPException) as exc:
            await service.validate_launch(
                session, {"state": state2, "id_token": "stub"}
            )
        assert "nonce" in exc.value.detail.lower()

        # 5) An unregistered deployment_id is rejected.
        redirect = await service.oidc_login(session, login_params)
        state3 = parse_qs(urlparse(redirect).query)["state"][0]
        nonce3 = parse_qs(urlparse(redirect).query)["nonce"][0]
        box["claims"] = _claims(nonce3, deployment_id="rogue-deployment")
        with pytest.raises(HTTPException) as exc:
            await service.validate_launch(
                session, {"state": state3, "id_token": "stub"}
            )
        assert "deployment" in exc.value.detail.lower()

    await engine.dispose()


def test_login_and_launch_flow(monkeypatch):
    asyncio.run(_scenario(monkeypatch))
