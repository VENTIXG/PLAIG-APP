# Security audit (version 0.9.0)

Scope: the code, the deployment files (Dockerfiles, Compose, Caddy), the web app including its service
worker, the dependencies, the git history and the GitHub automation. Method: code review of every path that
handles credentials, sessions, authorization, uploads, logs and configuration; probes against a running stack;
automated tests for every control listed as verified. It builds on the Phase 5 review (docs/SECURITY.md §7,
OWASP-informed), which remains valid; this document records what the production-readiness audit added.

Nothing here is a certification. Technical safeguards do not by themselves establish compliance with the
GDPR or any other law; the items that need legal review are listed in docs/PRIVACY.md §6.

## 1. Findings

| ID | Severity | Finding | Status |
|---|---|---|---|
| B2 | High | One client address for all users behind the web container: anyone could block sign-in for everybody, audit address hashes meaningless | Fixed, verified |
| B4 | Medium | Production accepted cookies without `Secure`, test-fixture models, disabled job dispatch, wildcard CORS with credentials, non-PostgreSQL databases | Fixed, verified |
| B3 | Medium | No password recovery (users locked out permanently; pressure to share accounts) | Fixed, verified |
| B9 | Medium | `.env` security settings (rate limits, CORS, providers) silently not applied in Docker | Fixed, verified |
| B5 | Low | Swagger UI and the OpenAPI schema (scripts from a public CDN) served in production | Fixed, verified |
| B6 | Low | Member status changed before the institution check (platform administrators only) | Fixed, verified |

Details, causes and evidence: docs/BUGS_AND_FIXES.md. No Critical finding.

## 2. Controls and evidence

| Area | Control | Evidence |
|---|---|---|
| Passwords | Argon2id hashes; strength rules count characters (Greek passphrases work); never logged or returned | Phase 1–5 tests; `test_login_audited_without_secrets` |
| Password reset | 256-bit random single-use tokens stored as SHA-256 hashes, 24 h expiry, earlier links replaced, all sessions revoked on use, failed-sign-in counter cleared, identical answer for unknown/used/expired links, token kept in the URL fragment and removed from the address bar, institution scope enforced (404) | `tests/integration/test_password_reset.py` (7 tests), E2E reset flow |
| Sessions | random tokens stored hashed; cookies `HttpOnly`, `Secure` (enforced in production), `SameSite=Lax`; CSRF token required on every state-changing request | Phase 1 tests; B4 startup check |
| Sign-in throttling | per account and per client address; client address taken from `X-Forwarded-For` only when the request comes from the Compose network, and Caddy overwrites the client's header | unit test + Docker check (B2) |
| Authorization | every lookup scoped through `ag_core/authz.py`; out of scope is 404; IDOR tests for each object endpoint, including the new reset endpoint | `test_scope_out_of_institution_members_and_platform_admins_are_404`, Phase 1–5 IDOR tests |
| Startup | the API and the worker refuse unsafe production settings and a missing or short `AG_SECRET_KEY` | `test_production_refuses_unsafe_settings_at_startup` and 2 more |
| Browser | CSP limits scripts, connections, forms and frames to the application's own origin (`frame-ancestors 'none'`, `object-src 'none'`); `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`; HSTS from Caddy | headers checked in the Docker runs (`v0.9.0-docker-*.txt`) |
| Secrets in the web app | the only build-time variables exposed to the browser are the version and the build tag (`NEXT_PUBLIC_AG_VERSION`, `NEXT_PUBLIC_AG_BUILD`); no API key exists in frontend code | inspection of `apps/web` |
| Device storage (PWA) | the service worker caches only build files, icons and the offline page; it never handles `/api/` and never stores pages, documents or reports; `localStorage` holds only `ag-lang` and `ag-theme` | `apps/web/tests/pwa.test.ts`, E2E "the service worker stores build files only…" |
| Uploads | the same size limit on every hop (Caddy, web proxy, API); sandboxed extraction; macros and scripts never executed | B1 tests; Phase 1/5 docproc tests |
| Logs | no document text in application logs or audit details; client addresses and e-mails only as keyed hashes | `test_document_text_not_written_to_logs`, `test_audit_details_carry_no_text`, `test_login_audited_without_secrets` |
| Data deletion | the new `password_reset_tokens` table cascades from users; documents delete everything derived from them (Phase 1–5) | migration `0005`; `test_models_match_migrations` |
| Containers | both images run as unprivileged users; build-time CA secrets are BuildKit secrets and never stored in the images; Postgres, Valkey and the API are not published beyond 127.0.0.1 | `scripts/docker_acceptance.sh` image check; Compose files |
| Repository | `.env` ignored; no credentials in the history | gitleaks in CI (whole history) and a local pattern scan (§3) |
| Dependencies | lockfiles with exact versions; audits in CI; SBOMs with every release; Dependabot | §3 |
| CI permissions | workflows default to `contents: read`; only the release jobs get `packages: write` / `contents: write`; only GitHub's own actions are used, plus pinned tool images (gitleaks, Caddy) run with `docker run` | `.github/workflows/*.yml` |

## 3. Checks executed for this audit

| Check | Result |
|---|---|
| `pip-audit 2.9.0` on all 86 pinned Python packages (`uv export --all-groups`; the file has 239 lines with its comments) | No known vulnerabilities (2026-12-11) |
| `npm audit --omit=dev` and `npm audit` (web) | 0 vulnerabilities (2026-12-11) |
| Pattern scan of the full git history for private keys, cloud and GitHub tokens, JWTs | no match |
| Approximation of gitleaks' generic-key rule over the history | only false positives (import lines, header names, the clearly marked test key `test-secret-key-not-for-production`) |
| gitleaks v8.28.0 over the whole history, in CI on every push and here (built from its source module, because its image host is blocked in this sandbox) | three findings, none a credential: a synthetic token in a unit test, a variable name in the acceptance script, and a comment in `.gitleaksignore` that quoted the latter. Each is ignored by fingerprint; the scan then finds nothing (`v0.9.0-secret-scan.txt`; CI: docs/FINAL_PROJECT_STATUS.md §8) |
| Probe of the forwarded-address chain (B2) before and after the fix | before: one address for everybody; after: the address Caddy sees, forged headers ignored |
| Production start with each unsafe setting | refused, with the setting named |

## 4. Residual risks and recommendations

1. **Forged `X-Forwarded-For` from the server itself.** The web port accepts the header from any local
   process. The port is bound to 127.0.0.1; keep it so (docs/PRODUCTION_DEPLOYMENT.md §4).
2. **Reset links are delivered by people.** An administrator passes the link to the user. It expires after
   24 hours and works once; send it through a channel you would trust with a temporary password.
3. **No multi-factor authentication or single sign-on.** Not implemented. Institutions that require them
   should put AcademicGuard behind their identity-aware proxy or plan an integration.
4. **`script-src` allows inline scripts** (`'unsafe-inline'`), because Next.js emits inline bootstrap scripts
   and no nonce pipeline exists yet. Scripts from other origins are still blocked; React's output escaping
   is the main defence against injected markup. A nonce-based CSP would remove this allowance.
5. **GitHub Actions are pinned to major versions, not commit hashes**, and the gitleaks and Caddy images to
   tags, not digests. Dependabot proposes updates; pinning to hashes would harden the supply chain further.
6. **The repository is public.** Never commit real documents, student data or exports; the test data is
   synthetic. gitleaks detects credentials, not personal data.
7. **Owner settings** (free for public repositories) that add protection: secret scanning with push
   protection, Dependabot security updates, a ruleset that requires the CI checks, CodeQL default setup
   (docs/GITHUB_RELEASE_GUIDE.md §2).
8. **Legal review.** Data-protection impact assessment, records of processing, retention periods and the
   lawful basis remain the institution's responsibility (docs/PRIVACY.md §6).

Report security issues privately to the maintainers, not in public issues (docs/SECURITY.md).
