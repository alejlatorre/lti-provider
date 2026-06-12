"""Deep Linking (LTI-DL) response signing.

When the platform launches the tool with an ``LtiDeepLinkingRequest`` the tool
must respond with a signed ``LtiDeepLinkingResponse`` JWT containing the selected
content items, POSTed back to the platform's ``deep_link_return_url``. This module
builds the default content item and signs the response.
"""

from __future__ import annotations

import secrets
import time
from typing import Any

from app.config import settings
from app.constants import LTI_VERSION, Claim, MessageType
from app.models.lti import LTIPlatform
from app.services.jwt_service import encode_tool_jwt


def default_resource_link_item(title: str | None = None) -> dict[str, Any]:
    """A single ``ltiResourceLink`` content item pointing back at this tool."""
    return {
        "type": "ltiResourceLink",
        "title": title or settings.APP_NAME,
        "url": settings.launch_url,
    }


def build_deep_linking_response(
    *,
    platform: LTIPlatform,
    deployment_id: str,
    deep_linking_settings: dict[str, Any],
    content_items: list[dict[str, Any]] | None = None,
) -> str:
    """Build and sign the ``LtiDeepLinkingResponse`` JWT."""
    now = int(time.time())
    items = (
        content_items if content_items is not None else [default_resource_link_item()]
    )

    payload = {
        "iss": platform.client_id,
        "aud": platform.issuer,
        "iat": now,
        "exp": now + 600,
        "nonce": secrets.token_urlsafe(16),
        Claim.MESSAGE_TYPE: MessageType.DEEP_LINKING_RESPONSE,
        Claim.VERSION: LTI_VERSION,
        Claim.DEPLOYMENT_ID: deployment_id,
        Claim.DL_CONTENT_ITEMS: items,
    }

    # Echo back the opaque `data` value the platform sent, if any.
    data = deep_linking_settings.get("data")
    if data:
        payload[Claim.DL_DATA] = data

    return encode_tool_jwt(payload)


def return_url(deep_linking_settings: dict[str, Any]) -> str | None:
    return deep_linking_settings.get("deep_link_return_url")
