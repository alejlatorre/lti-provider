import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config import settings
from app.constants import TOOL_SCOPES, MessageType
from app.models.database import get_session
from app.models.lti import LTILaunch, LTIPlatform
from app.services import ags, deep_linking, nrps
from app.services.keys import key_manager
from app.services.lti import LTILaunchMessage, LTIService
from app.services.session import decode_session, encode_session

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()
lti_service = LTIService()


# --------------------------------------------------------------------------- #
# Tool metadata
# --------------------------------------------------------------------------- #
@router.get("/lti/config")
async def lti_config() -> dict[str, Any]:
    """Canvas LTI 1.3 dynamic-registration / developer-key configuration."""
    return {
        "title": settings.APP_NAME,
        "description": settings.TOOL_DESCRIPTION,
        "oidc_initiation_url": settings.login_url,
        "target_link_uri": settings.launch_url,
        "public_jwk_url": settings.jwks_url,
        "scopes": TOOL_SCOPES,
        "extensions": [
            {
                "platform": "canvas.instructure.com",
                "settings": {
                    "platform": "canvas.instructure.com",
                    "text": settings.APP_NAME,
                    "icon_url": settings.TOOL_ICON_URL,
                    "placements": [
                        {
                            "placement": "course_navigation",
                            "enabled": True,
                            "default": "enabled",
                            "text": settings.APP_NAME,
                            "message_type": MessageType.RESOURCE_LINK_REQUEST,
                            "target_link_uri": settings.launch_url,
                        },
                        {
                            "placement": "link_selection",
                            "enabled": True,
                            "text": settings.APP_NAME,
                            "message_type": MessageType.DEEP_LINKING_REQUEST,
                            "target_link_uri": settings.launch_url,
                        },
                    ],
                },
            }
        ],
    }


@router.get("/.well-known/jwks.json")
async def get_jwks() -> dict[str, Any]:
    """Serve the tool's stable public JWK set (verifies tokens the tool signs)."""
    return key_manager.jwks


# --------------------------------------------------------------------------- #
# OIDC login → launch
# --------------------------------------------------------------------------- #
@router.get("/lti/login")
async def lti_login_get(
    request: Request, db: AsyncSession = Depends(get_session)
) -> RedirectResponse:
    """OIDC third-party login initiation (GET form used by some platforms)."""
    return await _login(request, db)


@router.post("/lti/login")
async def lti_login_post(
    request: Request, db: AsyncSession = Depends(get_session)
) -> RedirectResponse:
    """OIDC third-party login initiation (POST form used by Canvas)."""
    return await _login(request, db)


async def _login(request: Request, db: AsyncSession) -> RedirectResponse:
    params = await _merged_params(request)
    auth_url = await lti_service.oidc_login(db, params)
    return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)


@router.post("/lti/launch")
async def lti_launch(
    request: Request, db: AsyncSession = Depends(get_session)
) -> Response:
    """Resource-link launch and Deep Linking request entry point."""
    form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
    message, platform, launch = await lti_service.validate_launch(db, form)
    logger.info(
        "LTI launch: type=%s iss=%s sub=%s role=%s",
        message.message_type,
        message.issuer,
        message.sub,
        message.role,
    )

    if message.is_deep_linking:
        return _deep_linking_response(platform, message)

    token = encode_session(
        {
            "launch_id": launch.id,
            "name": message.name,
            "email": message.email,
            "role": message.role,
        }
    )
    return RedirectResponse(
        url=f"{settings.redirect_url}?lti={token}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# --------------------------------------------------------------------------- #
# LTI Advantage service demos (called from the tool UI with the launch token)
# --------------------------------------------------------------------------- #
@router.get("/lti/names-and-roles")
async def names_and_roles(
    request: Request, db: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """NRPS: return the course roster for the launch's context."""
    launch, platform = await _resolve_launch(request, db)
    if not launch.nrps_url:
        raise HTTPException(
            status_code=400, detail="This launch had no Names and Roles service"
        )
    members = await nrps.get_members(platform=platform, memberships_url=launch.nrps_url)
    return {"count": len(members), "members": members}


@router.get("/lti/line-items")
async def line_items(
    request: Request, db: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """AGS: list the gradebook line items available to the launch's context."""
    launch, platform = await _resolve_launch(request, db)
    if not launch.ags_lineitems:
        raise HTTPException(
            status_code=400, detail="This launch had no Assignment and Grade service"
        )
    items = await ags.list_line_items(
        platform=platform, lineitems_url=launch.ags_lineitems
    )
    return {"count": len(items), "line_items": items}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
async def _merged_params(request: Request) -> dict[str, Any]:
    params: dict[str, Any] = dict(request.query_params)
    if request.method == "POST":
        params.update(
            {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
        )
    return params


async def _resolve_launch(
    request: Request, db: AsyncSession
) -> tuple[LTILaunch, LTIPlatform]:
    """Authenticate a service call via the launch token (`?lti=` or Bearer header)."""
    token = request.query_params.get("lti")
    if not token:
        auth = request.headers.get("Authorization", "")
        token = auth.split(" ", 1)[1] if auth.lower().startswith("bearer ") else None
    if not token:
        raise HTTPException(status_code=401, detail="Missing launch token")
    try:
        data = decode_session(token)
    except Exception as error:
        raise HTTPException(status_code=401, detail=f"Invalid launch token: {error}")

    launch = await db.get(LTILaunch, data.get("launch_id"))
    if not launch:
        raise HTTPException(status_code=404, detail="Launch not found")
    platform = await db.get(LTIPlatform, launch.platform_id)
    if not platform:
        raise HTTPException(status_code=404, detail="Platform not found")
    return launch, platform


def _deep_linking_response(
    platform: LTIPlatform, message: LTILaunchMessage
) -> HTMLResponse:
    target = deep_linking.return_url(message.deep_linking_settings)
    if not target:
        raise HTTPException(
            status_code=400, detail="Deep Linking request missing deep_link_return_url"
        )
    jwt_response = deep_linking.build_deep_linking_response(
        platform=platform,
        deployment_id=message.deployment_id,
        deep_linking_settings=message.deep_linking_settings,
    )
    html = f"""<!DOCTYPE html>
<html><head><title>Returning to your LMS…</title></head>
<body onload="document.forms[0].submit()">
  <form action="{target}" method="POST">
    <input type="hidden" name="JWT" value="{jwt_response}" />
    <noscript><button type="submit">Continue</button></noscript>
  </form>
</body></html>"""
    return HTMLResponse(content=html)
