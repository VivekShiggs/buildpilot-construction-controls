"""Application configuration.

All environment/deployment concerns live here. Business logic must never read
environment variables directly; it depends on `settings` instead.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List, Literal, Tuple

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent

_APP_ENV = os.getenv("APP_ENV", "development")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR / f".env.{_APP_ENV}"), str(BASE_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "BuildPilot"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    api_prefix: str = "/api"
    frontend_dir: Path = BASE_DIR / "frontend"

    # Security
    secret_key: str = "dev-only-insecure-secret-change-me"
    access_token_minutes: int = 720
    invitation_expire_days: int = 7
    login_max_attempts: int = 8
    login_window_minutes: int = 15
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"
    allowed_hosts: str = "*"
    secure_headers: bool = True

    # Database
    database_url: str = f"sqlite:///{BASE_DIR / 'var' / 'buildpilot-dev.db'}"
    auto_create_tables: bool = True

    # Storage: "local" for development, "s3" for AWS (private bucket + IAM role)
    storage_backend: Literal["local", "s3"] = "local"
    local_storage_path: Path = BASE_DIR / "var" / "storage"
    max_upload_mb: int = 25
    aws_region: str = "eu-west-1"
    s3_bucket: str = ""
    s3_prefix: str = "documents"
    presigned_url_seconds: int = 300

    # Operational
    log_level: str = "INFO"
    enable_api_docs: bool = True
    seed_demo_data: bool = False

    @field_validator("secret_key")
    @classmethod
    def _secret_min_length(cls, value: str) -> str:
        if len(value) < 16:
            raise ValueError("SECRET_KEY must be at least 16 characters")
        return value

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_host_list(self) -> List[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @model_validator(mode="after")
    def _validate_environment(self) -> "Settings":
        if self.app_env in ("staging", "production"):
            if self.secret_key == "dev-only-insecure-secret-change-me":
                raise ValueError("SECRET_KEY must be set for staging/production")
            if self.database_url.startswith("sqlite"):
                raise ValueError("PostgreSQL DATABASE_URL is required outside development")
            if self.storage_backend != "s3":
                raise ValueError("S3 storage is required outside development")
            if self.debug:
                raise ValueError("DEBUG must be false outside development")
        return self

    @property
    def is_production_like(self) -> bool:
        return self.app_env in ("staging", "production")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
