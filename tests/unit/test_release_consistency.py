"""Version and deployment-configuration consistency (production-readiness audit B1, B2, B8, B9)."""

import json
import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_one_version_everywhere():
    import ag_core

    py = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    web = json.loads((ROOT / "apps/web/package.json").read_text())["version"]
    lock = json.loads((ROOT / "apps/web/package-lock.json").read_text())["version"]
    assert py == web == lock == ag_core.__version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", py)  # same string in PEP 440 and SemVer: tags are v<version>
    changelog = (ROOT / "CHANGELOG.md").read_text()
    assert f"## [{py}]" in changelog


def test_upload_limit_is_the_same_in_the_api_the_web_proxy_and_caddy():
    """B1: Next.js truncated proxied bodies at 10 MB; every hop must accept the API's maximum upload.

    One setting, AG_PROXY_MAX_BODY_MB (MiB), drives the web proxy (build time) and Caddy, with the same default.
    """
    from ag_core.config import Settings

    api_mib = Settings.model_fields["max_upload_bytes"].default / (1024 * 1024)
    next_cfg = (ROOT / "apps/web/next.config.ts").read_text()
    assert "proxyClientMaxBodySize" in next_cfg and "* 1024 * 1024" in next_cfg
    defaults = {
        "next.config.ts": re.search(r'AG_PROXY_MAX_BODY_MB \?\? "(\d+)"', next_cfg),
        "web.Dockerfile": re.search(r"ARG AG_PROXY_MAX_BODY_MB=(\d+)",
                                    (ROOT / "infrastructure/docker/web.Dockerfile").read_text()),
        "docker-compose.yml": re.search(r"AG_PROXY_MAX_BODY_MB: \$\{AG_PROXY_MAX_BODY_MB:-(\d+)\}",
                                        (ROOT / "docker-compose.yml").read_text()),
        "docker-compose.institutional.yml": re.search(r"AG_PROXY_MAX_BODY_MB: \$\{AG_PROXY_MAX_BODY_MB:-(\d+)\}",
                                                      (ROOT / "docker-compose.institutional.yml").read_text()),
        "Caddyfile": re.search(r"max_size \{\$AG_PROXY_MAX_BODY_MB:(\d+)\}MiB",
                               (ROOT / "infrastructure/caddy/Caddyfile").read_text()),
    }
    assert all(defaults.values()), [k for k, v in defaults.items() if not v]
    values = {int(m.group(1)) for m in defaults.values()}
    assert len(values) == 1, defaults
    assert values.pop() >= api_mib * 1.05  # room for multipart overhead


def _compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text())


def test_settings_in_dot_env_reach_every_backend_container():
    """B9: Compose passed only a fixed list of AG_* variables, so limits, retention, providers and rate limits
    set in .env were silently ignored by the containers."""
    compose = _compose()
    for name in ("migrate", "api", "worker", "beat"):
        service = compose["services"][name]
        assert service["env_file"] == [{"path": ".env", "required": False}], name
        env = service["environment"]
        # the wiring between containers is fixed by Compose and wins over .env (environment > env_file)
        assert env["AG_STORAGE_ROOT"] == "/data/storage", name
        assert env["AG_DATABASE_URL"].startswith("postgresql+psycopg://academicguard:"), name
        assert "@postgres:5432/" in env["AG_DATABASE_URL"], name
        assert env["AG_JOB_DISPATCH"] == "celery", name
    assert "storage:/data/storage" in compose["services"]["api"]["volumes"]


def test_env_example_lists_every_setting_with_a_valid_example():
    from ag_core.config import Settings

    text = (ROOT / ".env.example").read_text()
    missing = [n for n in Settings.model_fields if f"AG_{n.upper()}=" not in text]
    assert not missing, missing
    examples = re.findall(r"^#? ?AG_([A-Z0-9_]+)=(.+)$", text, flags=re.M)
    assert examples
    for name, value in examples:
        field = name.lower()
        if field in Settings.model_fields:  # Compose-only variables (ports, subnet, host) are not settings
            Settings(_env_file=None, **{field: value.strip()})  # raises if the example would not parse


def test_api_trusts_forwarded_addresses_only_from_the_compose_network():
    """B2: the web proxy forwards X-Forwarded-For unchanged; only the Compose subnet is trusted for it."""
    compose = (ROOT / "docker-compose.yml").read_text()
    trusted = re.search(r"FORWARDED_ALLOW_IPS: \$\{AG_DOCKER_SUBNET:-([0-9./]+)\}", compose).group(1)
    subnet = re.search(r"- subnet: \$\{AG_DOCKER_SUBNET:-([0-9./]+)\}", compose).group(1)
    assert trusted == subnet and "*" not in trusted
    assert "--proxy-headers" in (ROOT / "infrastructure/docker/python.Dockerfile").read_text()
    caddy_directives = [ln for ln in (ROOT / "infrastructure/caddy/Caddyfile").read_text().splitlines()
                        if not ln.strip().startswith("#")]
    assert not any("trusted_proxies" in ln for ln in caddy_directives)  # Caddy overwrites client-sent XFF
