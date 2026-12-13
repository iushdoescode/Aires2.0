from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Paths resolve from the backend folder, wherever the server is started from
BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # Database: SQLite locally, Supabase Postgres in production
    # e.g. postgresql+psycopg://postgres.xxxx:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'aires.db').as_posix()}"

    # Object store: "local" (./uploads) or "supabase"
    storage_backend: str = "local"
    local_upload_dir: str = str(BACKEND_DIR / "uploads")
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_bucket: str = "resumes"

    # LLM: "groq" (free tier, OpenAI-compatible) or "anthropic"
    llm_provider: str = "groq"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"

    # LiveKit (cloud.livekit.io free plan)
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    # Speech models for the interviewer agent, served through LiveKit Inference
    agent_stt: str = "deepgram/nova-3"
    agent_tts: str = "cartesia/sonic-3"

    # Embeddings for interview-prep retrieval (dash.voyageai.com). Without a key a local hashed
    # word vector stands in, so the feature still runs end to end in development and tests.
    voyage_api_key: str = ""
    voyage_model: str = "voyage-4-lite"
    embedding_dimension: int = 512

    cors_origins: str = "http://localhost:5173"
    max_upload_bytes: int = 5 * 1024 * 1024

    # ---- Auth ----
    # Signs access tokens. Must be a long random secret in production (python -c "import secrets; print(secrets.token_urlsafe(48))")
    jwt_secret: str = ""
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    # Where the browser app lives, for links in emails and the Google redirect back
    frontend_url: str = "http://localhost:5173"
    # Public URL of this API, for the Google OAuth callback
    api_url: str = "http://localhost:8000"
    # Refresh-token cookie. Production over HTTPS: COOKIE_SECURE=true
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    # Google sign-in (console.cloud.google.com > APIs & Services > Credentials > OAuth client ID, type Web)
    google_client_id: str = ""
    google_client_secret: str = ""
    # Outgoing email for verification and password reset. Without SMTP, links are printed to the server log.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""

    @field_validator("frontend_url", "api_url", "livekit_url", "supabase_url", mode="after")
    @classmethod
    def _no_trailing_slash(cls, value: str) -> str:
        # "https://site.app/" + "/api/..." would give "//api", which Google rejects as a different redirect URI
        return value.strip().rstrip("/")

    @field_validator("cors_origins", mode="after")
    @classmethod
    def _clean_origins(cls, value: str) -> str:
        # Browsers send origins without a trailing slash, so "https://site.app/" would never match
        return ",".join(o.strip().rstrip("/") for o in value.split(",") if o.strip())

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def signing_secret(self) -> str:
        if self.jwt_secret:
            return self.jwt_secret
        if self.database_url.startswith("sqlite"):
            return "dev-only-insecure-secret-change-me-0123456789"  # local development only
        raise RuntimeError("Set JWT_SECRET in backend/.env before running against a real database.")

    @property
    def livekit_enabled(self) -> bool:
        return bool(self.livekit_url and self.livekit_api_key and self.livekit_api_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
