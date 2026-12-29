"""Load cấu hình từ .env và backend/config/folders.yaml, validate biến môi trường."""

from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    supabase_url: str = ""
    supabase_service_role_key: str = ""
    gemini_api_key: str = ""
    allowed_emails: str = ""
    google_web_client_id: str = ""
    allow_dev_auth: bool = True
    google_credentials_path: str = "backend/credentials.json"
    google_token_path: str = "backend/token.json"
    folders_config_path: str = "backend/config/folders.yaml"
    gemini_generation_model: str = "gemini-3.5-flash-lite"

    @property
    def allowed_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.allowed_emails.split(",") if e.strip()}

    def validate_required(self, *, require_allowed_emails: bool = True) -> None:
        missing = []
        if not self.supabase_url.strip():
            missing.append("SUPABASE_URL")
        if not self.supabase_service_role_key.strip():
            missing.append("SUPABASE_SERVICE_ROLE_KEY")
        if not self.gemini_api_key.strip():
            missing.append("GEMINI_API_KEY")
        if require_allowed_emails and not self.allowed_email_set:
            missing.append("ALLOWED_EMAILS")
        if missing:
            raise RuntimeError(f"Thiếu biến môi trường bắt buộc: {', '.join(missing)}")


def load_folders_config(path: str | Path = "backend/config/folders.yaml") -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


settings = Settings()
