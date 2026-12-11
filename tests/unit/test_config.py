"""Settings safety checks."""

import pytest


def test_server_secret_fails_closed():
    from ag_core.config import Settings

    for env in ("development", "production"):
        with pytest.raises(RuntimeError):
            Settings(environment=env, secret_key="").require_secret()
    with pytest.raises(RuntimeError):
        Settings(environment="production", secret_key="short").require_secret()
    assert Settings(environment="production", secret_key="x" * 40).require_secret() == b"x" * 40
    assert Settings(environment="test", secret_key="").require_secret()


def _prod(**kw):
    from ag_core.config import Settings

    # explicit values: the test suite's environment (AG_COOKIE_SECURE=false, fixtures allowed, inline jobs)
    base = {"environment": "production", "secret_key": "x" * 40, "cookie_secure": True,
            "allow_test_fixture_models": False, "job_dispatch": "celery",
            "database_url": "postgresql+psycopg://academicguard@db:5432/academicguard"}
    return Settings(**{**base, **kw})


def test_production_refuses_unsafe_settings_at_startup():
    """Production-readiness audit B4: unsafe production settings stop the API and the worker."""
    s = _prod(cookie_secure=False, allow_test_fixture_models=True, job_dispatch="none", cors_origins="*",
              database_url="sqlite:///academicguard.db", ai_report_suppress_below_percent=150.0, log_level="LOUD")
    problems = s.startup_problems()
    for name in ("AG_COOKIE_SECURE", "AG_ALLOW_TEST_FIXTURE_MODELS", "AG_JOB_DISPATCH", "AG_CORS_ORIGINS",
                 "AG_DATABASE_URL", "AG_AI_REPORT_SUPPRESS_BELOW_PERCENT", "AG_LOG_LEVEL"):
        assert any(name in p for p in problems), name
    with pytest.raises(RuntimeError) as exc:
        s.validate_startup()
    assert "x" * 40 not in str(exc.value) and "sqlite" not in str(exc.value)  # names only, never values


def test_safe_production_settings_and_development_defaults_start():
    _prod().validate_startup()
    _prod(cors_origins="https://ag.example.edu, https://other.example.edu").validate_startup()
    from ag_core.config import Settings

    # development may use plain-HTTP cookies and inline jobs; CORS wildcards are refused everywhere
    assert Settings(environment="development", cookie_secure=False, job_dispatch="inline").startup_problems() == []
    assert Settings(environment="development", cors_origins="https://a.example, *").startup_problems()


def test_api_docs_are_off_in_production_unless_enabled():
    """Production-readiness audit B5: Swagger UI loads CDN scripts; the schema is not published in production."""
    from ag_core.config import Settings

    assert _prod().api_docs_effective is False
    assert _prod(api_docs_enabled=True).api_docs_effective is True
    assert Settings(environment="development").api_docs_effective is True
    assert Settings(environment="test", api_docs_enabled=False).api_docs_effective is False
