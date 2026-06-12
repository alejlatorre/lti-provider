import html

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config import settings
from app.models.database import get_session
from app.models.lti import LTILaunch
from app.services.session import decode_session

router = APIRouter()


@router.get("/home", response_class=HTMLResponse)
async def home_app(
    lti: str | None = None, db: AsyncSession = Depends(get_session)
) -> HTMLResponse:
    """The tool UI, reached after a successful launch with a session token."""
    if not lti:
        return HTMLResponse(
            _page("<p>Open this tool from your LMS.</p>"), status_code=400
        )

    try:
        data = decode_session(lti)
    except Exception:
        return HTMLResponse(
            _page("<p>Invalid or expired session.</p>"), status_code=401
        )

    launch = await db.get(LTILaunch, data.get("launch_id"))
    if not launch:
        return HTMLResponse(_page("<p>Launch not found.</p>"), status_code=404)

    rows = "".join(
        _row(label, value)
        for label, value in [
            ("Name", launch.name),
            ("Email", launch.email),
            ("Role", launch.role),
            ("Context", launch.context_title or launch.context_id),
            ("Resource link", launch.resource_link_id),
            ("Platform (iss)", launch.issuer),
            ("Deployment", launch.deployment_id),
        ]
        if value
    )

    services = []
    if launch.nrps_url:
        services.append(
            f'<li><a href="/lti/names-and-roles?lti={html.escape(lti)}" target="_blank">'
            "Names &amp; Roles (course roster)</a></li>"
        )
    if launch.ags_lineitems:
        services.append(
            f'<li><a href="/lti/line-items?lti={html.escape(lti)}" target="_blank">'
            "Assignment &amp; Grades (line items)</a></li>"
        )
    services_html = (
        f"<h2>LTI Advantage services</h2><ul>{''.join(services)}</ul>"
        if services
        else "<p><em>No AGS/NRPS services were offered in this launch.</em></p>"
    )

    body = f"""
    <h1>{html.escape(settings.APP_NAME)}</h1>
    <p>Launched successfully from your LMS via LTI 1.3.</p>
    <table>{rows}</table>
    {services_html}
    """
    return HTMLResponse(_page(body))


def _row(label: str, value: str) -> str:
    return (
        f"<tr><th style='text-align:left;padding-right:1rem'>{html.escape(label)}</th>"
        f"<td>{html.escape(str(value))}</td></tr>"
    )


def _page(body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <title>{html.escape(settings.APP_NAME)}</title>
    <style>
      body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #222; }}
      table {{ border-collapse: collapse; margin: 1rem 0; }}
      th, td {{ padding: .25rem .5rem; border-bottom: 1px solid #eee; }}
      a {{ color: #256eff; }}
    </style>
  </head>
  <body><div id="app">{body}</div></body>
</html>"""
