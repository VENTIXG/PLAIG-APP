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
    # Job queue (Celery broker). Unset = redis_url. The Windows app's one-PC mode uses the database itself:
    # "sqla+postgresql+psycopg://..." (kombu's SQLAlchemy transport), so no Redis is needed there.
    broker_url: str | None = None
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
    # AI-writing models (Phase 3): registry artifact_uri values are file names inside this directory
    ai_model_dir: str = "ml/artifacts"
    # AI-writing reporting policy (Phase 4): when set, an "available" result whose flagged share of
    # analysed words is above 0 and below this percentage is shown to ordinary report viewers
    # (teachers) only as "below the reporting threshold": the share, the window probabilities and
    # the flagged windows are removed from their API responses. Institution admins see the full
    # result. None (default) = no suppression. Application policy, not a scientific threshold.
    ai_report_suppress_below_percent: float | None = None
    # TEST FIXTURE models (tests/fixtures/ai_models.py) react to an artificial marker and are not detectors.
    # They may be registered and loaded only when this is true AND the environment is not production
    # (the test suite and the throw-away E2E database). Never enable in a real deployment.
    allow_test_fixture_models: bool = False

    # privacy
    default_retention_days: int | None = None  # None = keep until deleted by an authorised user
    external_transmission_enabled: bool = False  # documents are never sent to external services by default

    # similarity engine (docs/FINGERPRINTING.md, docs/SCORING_POLICY.md). Engineering defaults,
    # not values taken from any vendor: k-word shingles, winnowing window w, guarantee t = w + k - 1.
    similarity_k: int = 5
    similarity_w: int = 4
    similarity_report_min_match_words: int = 8
    similarity_max_candidates: int = 200
    similarity_max_hash_df: int = 100  # a hash found in more indexed source versions is skipped as boilerplate
    similarity_approximate_enabled: bool = True
    similarity_max_comparison_documents: int = 500
    similarity_lsh_enabled: bool = True
    # source ingestion
    source_url_ingestion_enabled: bool = False  # fetching public URLs as sources (operator opt-in)
    academic_providers: str = ""  # comma-separated: openalex,crossref (metadata lookup; operator opt-in)
    academic_provider_contact: str | None = None  # operator e-mail for polite API pools; never user data
    openalex_api_key: SecretStr | None = None
    internet_search_provider: str | None = None  # no adapter is implemented; see docs/SOURCE_PROVIDERS.md

    # per-user API rate limits, requests per minute (Phase 5; ag_core/ratelimit.py). 0 disables a bucket.
    api_rate_limit_write_per_minute: int = 120
    api_rate_limit_search_per_minute: int = 60
    api_rate_limit_export_per_minute: int = 30

    cors_origins: str = ""
    log_level: str = "INFO"
    # Interactive API documentation (Swagger UI, which loads its scripts from a CDN) and the OpenAPI schema.
    # None = enabled in development and test, disabled in production.
    api_docs_enabled: bool | None = None

    # password-reset links issued by an administrator or the CLI (no e-mail is sent by the application)
    password_reset_ttl_hours: int = Field(default=24, ge=1, le=168)

    @field_validator("storage_root")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.rstrip("/") or "/"

    @property
    def broker_url_effective(self) -> str:
        return self.broker_url or self.redis_url

    @property
    def broker_is_redis(self) -> bool:
        return self.broker_url_effective.startswith(("redis://", "rediss://"))

    @property
    def academic_provider_list(self) -> tuple[str, ...]:
        return tuple(x.strip().lower() for x in self.academic_providers.split(",") if x.strip())

    @property
    def ai_languages(self) -> tuple[str, ...]:
        return tuple(x.strip() for x in self.ai_qualifying_languages.split(",") if x.strip())

    @property
    def api_docs_effective(self) -> bool:
        return self.api_docs_enabled if self.api_docs_enabled is not None else self.environment != "production"

    def startup_problems(self) -> list[str]:
        """Settings that must stop the API or the worker from starting (operator-facing messages; no values)."""
        problems: list[str] = []
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        if any(o == "*" or not o.startswith(("https://", "http://")) for o in origins):
            problems.append("AG_CORS_ORIGINS must list explicit http(s) origins; '*' is not allowed with "
                            "credentialed requests")
        if not self.broker_url_effective.startswith(("redis://", "rediss://", "sqla+postgresql")):
            problems.append("AG_BROKER_URL must be a redis:// URL or a sqla+postgresql URL (the job queue)")
        if not self.database_url.startswith("postgresql"):
            problems.append("AG_DATABASE_URL must point to PostgreSQL (the only supported database)")
        if self.ai_report_suppress_below_percent is not None and not 0 < self.ai_report_suppress_below_percent <= 100:
            problems.append("AG_AI_REPORT_SUPPRESS_BELOW_PERCENT must be greater than 0 and at most 100")
        if self.log_level.upper() not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            problems.append("AG_LOG_LEVEL must be one of DEBUG, INFO, WARNING, ERROR, CRITICAL")
        if self.environment == "production":
            if not self.cookie_secure:
                problems.append("AG_COOKIE_SECURE must be true in production (session cookies only over HTTPS)")
            if self.allow_test_fixture_models:
                problems.append("AG_ALLOW_TEST_FIXTURE_MODELS must be false in production")
            if self.job_dispatch == "none":
                problems.append("AG_JOB_DISPATCH=none would never process uploaded documents; use celery")
        return problems

    def validate_startup(self) -> None:
        """Fail fast at API/worker start-up: missing secret or unsafe settings (production-readiness audit)."""
        self.require_secret()
        problems = self.startup_problems()
        if problems:
            raise RuntimeError("Invalid configuration:\n  - " + "\n  - ".join(problems))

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
