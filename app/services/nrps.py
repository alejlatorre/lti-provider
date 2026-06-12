"""Names and Role Provisioning Services (NRPS) client.

Fetches the course roster from the ``context_memberships_url`` captured in the
launch, following ``Link: rel="next"`` pagination. Requires the
``contextmembership.readonly`` scope.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.constants import Scope
from app.models.lti import LTIPlatform
from app.services.access_token import get_access_token

_MEMBERSHIP_MEDIA_TYPE = "application/vnd.ims.lti-nrps.v2.membershipcontainer+json"
_NEXT_LINK = re.compile(r'<([^>]+)>\s*;\s*rel="next"')


def _next_url(link_header: str | None) -> str | None:
    if not link_header:
        return None
    match = _NEXT_LINK.search(link_header)
    return match.group(1) if match else None


async def get_members(
    *, platform: LTIPlatform, memberships_url: str, role: str | None = None
) -> list[dict[str, Any]]:
    """Return all members in the context (optionally filtered by NRPS ``role``)."""
    token = await get_access_token(
        platform=platform, scopes=[Scope.MEMBERSHIP_READONLY]
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": _MEMBERSHIP_MEDIA_TYPE,
    }
    params = {"role": role} if role else None

    members: list[dict[str, Any]] = []
    url: str | None = memberships_url
    async with httpx.AsyncClient(timeout=30) as client:
        while url:
            response = await client.get(url, headers=headers, params=params)
            response.raise_for_status()
            members.extend(response.json().get("members", []))
            url = _next_url(response.headers.get("Link"))
            params = None  # the next link already encodes its query
    return members
