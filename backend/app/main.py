from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .db import engine, init_db
from .llm import llm_configured
from .routers import auth, history, interview, prep, resume


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


settings = get_settings()
app = FastAPI(title="AIRES API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,  # the refresh-token cookie
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Applied-Count", "X-Skipped-Lines"],
)
app.include_router(auth.router)
app.include_router(resume.router)
app.include_router(interview.router)
app.include_router(history.router)
app.include_router(prep.router)


@app.api_route("/api/health", methods=["GET", "HEAD"])
def health(deep: bool = False):
    """Liveness check. ?deep=true also runs a tiny database query, which keeps a free
    Supabase project from pausing; the scheduled keep-awake ping uses it."""
    body = {
        "ok": True,
        "llm": settings.llm_provider if llm_configured() else "mock",
        "livekit": settings.livekit_enabled,
        "storage": settings.storage_backend,
        "database": settings.database_url.split(":", 1)[0],
        "google": settings.google_enabled,
        "embeddings": settings.voyage_model if settings.voyage_api_key else "local",
    }
    if deep:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            body["databaseReachable"] = True
        except SQLAlchemyError:
            return JSONResponse({**body, "ok": False, "databaseReachable": False}, status_code=503)
    return body
