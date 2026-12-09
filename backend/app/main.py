from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import init_db
from .llm import llm_configured
from .routers import auth, history, interview, resume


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
    expose_headers=["Content-Disposition"],
)
app.include_router(auth.router)
app.include_router(resume.router)
app.include_router(interview.router)
app.include_router(history.router)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "llm": settings.llm_provider if llm_configured() else "mock",
        "livekit": settings.livekit_enabled,
        "storage": settings.storage_backend,
        "database": settings.database_url.split(":", 1)[0],
        "google": settings.google_enabled,
    }
