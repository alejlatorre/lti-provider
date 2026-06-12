"""Assignment and Grade Services (AGS) client.

Covers the common AGS operations against the ``lineitems`` endpoint captured in
the launch: list line items, read results, and post a score. Each call requests
the narrowest scope it needs via the client_credentials grant.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from app.constants import Scope
from app.models.lti import LTIPlatform
from app.services.access_token import get_access_token

_LINEITEM_CONTAINER_TYPE = "application/vnd.ims.lis.v2.lineitemcontainer+json"
_SCORE_TYPE = "application/vnd.ims.lis.v1.score+json"
_RESULT_CONTAINER_TYPE = "application/vnd.ims.lis.v2.resultcontainer+json"
_NEXT_LINK = re.compile(r'<([^>]+)>\s*;\s*rel="next"')


def _next_url(link_header: str | None) -> str | None:
    if not link_header:
        return None
    match = _NEXT_LINK.search(link_header)
    return match.group(1) if match else None


def _with_segment(lineitem_url: str, segment: str) -> str:
    """Append a sub-resource (``/scores``/``/results``) preserving any query string."""
    base, _, query = lineitem_url.partition("?")
    url = f"{base.rstrip('/')}{segment}"
    return f"{url}?{query}" if query else url


async def list_line_items(
    *, platform: LTIPlatform, lineitems_url: str
) -> list[dict[str, Any]]:
    token = await get_access_token(platform=platform, scopes=[Scope.LINE_ITEM_READONLY])
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": _LINEITEM_CONTAINER_TYPE,
    }
    items: list[dict[str, Any]] = []
    url: str | None = lineitems_url
    async with httpx.AsyncClient(timeout=30) as client:
        while url:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            payload = response.json()
            items.extend(payload if isinstance(payload, list) else [])
            url = _next_url(response.headers.get("Link"))
    return items


async def get_results(
    *, platform: LTIPlatform, lineitem_url: str
) -> list[dict[str, Any]]:
    token = await get_access_token(platform=platform, scopes=[Scope.RESULT_READONLY])
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": _RESULT_CONTAINER_TYPE,
    }
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            _with_segment(lineitem_url, "/results"), headers=headers
        )
        response.raise_for_status()
        payload = response.json()
    return payload if isinstance(payload, list) else []


async def submit_score(
    *,
    platform: LTIPlatform,
    lineitem_url: str,
    user_id: str,
    score_given: float,
    score_maximum: float,
    activity_progress: str = "Completed",
    grading_progress: str = "FullyGraded",
    comment: str | None = None,
) -> None:
    """Post a score for ``user_id`` to a line item (AGS Score publish)."""
    token = await get_access_token(platform=platform, scopes=[Scope.SCORE])
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": _SCORE_TYPE,
    }
    body = {
        "userId": user_id,
        "scoreGiven": score_given,
        "scoreMaximum": score_maximum,
        "timestamp": datetime.now(UTC).isoformat(),
        "activityProgress": activity_progress,
        "gradingProgress": grading_progress,
    }
    if comment:
        body["comment"] = comment

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            _with_segment(lineitem_url, "/scores"), headers=headers, json=body
        )
        response.raise_for_status()
