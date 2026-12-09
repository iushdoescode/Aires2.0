"""Object store for the original resume files: local disk or Supabase Storage."""
from pathlib import Path

import httpx

from .config import get_settings


def save_file(key: str, data: bytes, content_type: str) -> str:
    s = get_settings()
    if s.storage_backend == "supabase":
        url = f"{s.supabase_url}/storage/v1/object/{s.supabase_bucket}/{key}"
        headers = {
            "apikey": s.supabase_service_key,
            "Content-Type": content_type or "application/octet-stream",
            "x-upsert": "true",
        }
        # Legacy service_role keys are JWTs and also go in Authorization; newer sb_secret_ keys only use apikey
        if s.supabase_service_key.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {s.supabase_service_key}"
        res = httpx.post(url, content=data, headers=headers, timeout=30)
        res.raise_for_status()
        return f"supabase://{s.supabase_bucket}/{key}"

    path = Path(s.local_upload_dir) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return f"local://{path.as_posix()}"
