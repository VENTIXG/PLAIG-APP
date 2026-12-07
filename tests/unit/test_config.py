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
