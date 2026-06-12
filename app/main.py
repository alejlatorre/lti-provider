from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import RequestResponseEndpoint

from app.config import settings
from app.models.database import async_session, init_db
from app.routes.home import router as home_router
from app.routes.lti import router as lti_router
from app.services.lti import ensure_seed_platform


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    await init_db()
    async with async_session() as session:
        await ensure_seed_platform(session)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG_MODE,
    lifespan=lifespan,
)

# Launch and login arrive as top-level form POSTs, so CORS is only relevant for
# the tool's own UI/service fetches. No credentials are used (auth is a token).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(lti_router)
app.include_router(home_router)


@app.middleware("http")
async def add_security_headers(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Allow only registered LMS platforms to embed the tool in an iframe."""
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        f"frame-ancestors {settings.frame_ancestors};"
    )
    return response
