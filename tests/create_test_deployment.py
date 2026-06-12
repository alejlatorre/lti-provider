"""Seed a test platform + deployment directly in the database.

Useful for local launch testing without going through dynamic registration.
Run with: ``uv run python tests/create_test_deployment.py``
"""

import asyncio

from sqlmodel import select

from app.models.database import async_session
from app.models.lti import LTIDeployment, LTIPlatform


async def create_test_deployment():
    async with async_session() as session:
        result = await session.exec(
            select(LTIPlatform).where(
                LTIPlatform.issuer == "https://canvas.instructure.com",
                LTIPlatform.client_id == "10000000000001",
            )
        )
        platform = result.first()
        if platform is None:
            platform = LTIPlatform(
                issuer="https://canvas.instructure.com",
                client_id="10000000000001",
                name="Canvas",
                auth_login_url="https://sso.canvaslms.com/api/lti/authorize_redirect",
                auth_token_url="https://sso.canvaslms.com/login/oauth2/token",
                jwks_url="https://sso.canvaslms.com/api/lti/security/jwks",
            )
            session.add(platform)
            await session.commit()
            await session.refresh(platform)

        result = await session.exec(
            select(LTIDeployment).where(
                LTIDeployment.platform_id == platform.id,
                LTIDeployment.deployment_id == "1:test_deployment",
            )
        )
        if result.first() is None:
            session.add(
                LTIDeployment(
                    platform_id=platform.id, deployment_id="1:test_deployment"
                )
            )
            await session.commit()

        return platform


if __name__ == "__main__":
    asyncio.run(create_test_deployment())
