from app.config import Settings


def test_trailing_slashes_are_removed(monkeypatch):
    monkeypatch.setenv("API_URL", "https://aires2-0.vercel.app/")
    monkeypatch.setenv("FRONTEND_URL", " https://aires2-0.vercel.app// ")
    monkeypatch.setenv("CORS_ORIGINS", "https://aires2-0.vercel.app/, http://localhost:5173")
    s = Settings()
    assert f"{s.api_url}/api/auth/google/callback" == "https://aires2-0.vercel.app/api/auth/google/callback"
    assert s.frontend_url == "https://aires2-0.vercel.app"
    assert s.cors_origins == "https://aires2-0.vercel.app,http://localhost:5173"
