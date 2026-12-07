"""Application configuration (environment variables prefixed ``AG_``; see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AG_", env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    # No credentials in the default: set AG_DATABASE_URL, or rely on PGPASSWORD / ~/.pgpass.
    database_url: str = "postgresql+psycopg://academicguard@localhost:5432/academicguard"
    redis_url: str = "redis://localhost:6379/0"
    storage_root: str = "./var/storage"
    secret_key: SecretStr = Field(
        default=SecretStr(""),
        description="Server secret for HMACs (pseudonym references, IP hashing). Required outside tests.",
    )

    # sessions / auth
    session_cookie_name: str = "ag_session"
    csrf_cookie_name: str = "ag_csrf"
    session_absolute_hours: int = 12
    session_idle_minutes: int = 60
    cookie_secure: bool = True
    cookie_samesite: Literal["lax", "strict"] = "lax"
    login_max_failures_per_account: int = 5
    login_max_failures_per_ip: int = 30
    login_failure_window_minutes: int = 15
    password_min_length: int = 12
    argon2_time_cost: int = 3
    argon2_memory_kib: int = 65536
    argon2_parallelism: int = 4

    # uploads / ingestion
    max_upload_bytes: int = 100 * 1024 * 1024
    max_pages: int = 800
    max_text_chars: int = 5_000_000
    max_paste_chars: int = 500_000
    min_document_words: int = 20
    duplicate_policy: Literal["reject", "allow"] = "reject"

    # extraction sandbox / OCR
    extraction_isolation: bool = True
    extraction_memory_mb: int = 2048
    extraction_cpu_seconds: int = 300
    extraction_wall_seconds: int = 600
    ocr_enabled: bool = True
    ocr_command: str = "tesseract"
    ocr_languages: str = "ell+eng"
    ocr_dpi: int = 300

    # jobs
    job_dispatch: Literal["celery", "inline", "none"] = "celery"
    job_max_attempts: int = 3
    job_max_manual_retries: int = 5
    job_stale_after_seconds: int = 900
    job_requeue_queued_after_seconds: int = 120

    # qualifying text policy for AI-writing analysis (application policy, not a scientific limit)
    ai_min_qualifying_words: int = 300
    ai_max_qualifying_words: int = 30_000
    ai_qualifying_languages: str = "en,el"

    # privacy
    default_retention_days: int | None = None  # None = keep until deleted by an authorised user
    external_transmission_enabled: bool = False  # nothing in Phase 1 transmits documents externally

    cors_origins: str = ""
    log_level: str = "INFO"

    @field_validator("storage_root")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.rstrip("/") or "/"

    @property
    def ai_languages(self) -> tuple[str, ...]:
        return tuple(x.strip() for x in self.ai_qualifying_languages.split(",") if x.strip())

    def require_secret(self) -> bytes:
        """The server secret. Fails closed: only the test environment may run without one, so a
        deployment that forgets AG_ENVIRONMENT never silently uses a shared default secret."""
        value = self.secret_key.get_secret_value()
        if not value:
            if self.environment != "test":
                raise RuntimeError("AG_SECRET_KEY must be set (generate one with: "
                                   "python -c \"import secrets; print(secrets.token_urlsafe(48))\")")
            value = "test-only-secret-not-for-use-outside-the-test-suite"
        if len(value) < 32 and self.environment == "production":
            raise RuntimeError("AG_SECRET_KEY must be at least 32 characters in production")
        return value.encode()


@lru_cache
def get_settings() -> Settings:
    return Settings()
