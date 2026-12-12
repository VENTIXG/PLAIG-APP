# Final project status (version 0.9.0)

This is the state of AcademicGuard AI at version 0.9.0 (2026-12-11), after the production-readiness work
described in docs/FULL_CODEBASE_AUDIT.md. Each item is in one of five categories:

* **Implemented and verified**: the feature exists, and a test that ran in this work checked it. The evidence
  is named; the raw output is in `docs/test-results/` (see docs/TEST_RESULTS.md).
* **Implemented, not fully verified**: the code or configuration exists, but part of it could not be run here.
* **Partial**: it works within stated limits, or it is experimental.
* **Not implemented**.
* **Blocked by external factors**: it needs data, access, hardware or a decision that this work did not have.

**No production deployment was made.** The Docker stacks in the test record ran only inside the development
sandbox, were removed afterwards, and handled synthetic data only. Deploying to an institution's server is a
step for the owner (§7).

## 1. Implemented and verified

| Area | What | Evidence |
|---|---|---|
| Accounts | Argon2id passwords, sessions, CSRF, sign-in lockout, roles, no public registration | pytest (auth suites); E2E `01-auth` |
| Accounts | Password recovery with single-use links issued by administrators or the CLI (B3) | `test_password_reset.py` (7 tests); E2E `09` |
| Authorization | Every lookup scoped; outside scope is 404; tenant isolation | `test_tenant_isolation_sweep.py` (68 operations); IDOR tests; acceptance step 22 |
| Documents | Upload and paste of PDF, DOCX, TXT and RTF; type, size, zip-bomb and encryption checks; sandboxed extraction with exact offsets | pytest; acceptance steps 6–9 |
| Documents | Large files through the web address, up to the 100 MiB limit (B1) | E2E `09` (12 MB); institutional profile (17,332,626 bytes through Caddy) |
| Documents | OCR of scanned pages with Tesseract (Greek, English): native installation, and inside the production backend image | pytest OCR tests; CI job *Docker* (§8) |
| Similarity | Repositories, indexing, exact and approximate verified matches, Greek handling, exclusions with revisions, source search | pytest (independent English and Greek validation); E2E `02`, `03`; acceptance steps 10–14 |
| Reports | Report viewer, side-by-side comparison, PDF/CSV/JSON exports equal to the stored values | E2E `03`; acceptance step 18 |
| AI writing | The engine reports "model unavailable" with no number, because no model is validated | acceptance step 15; E2E `04` |
| Interface | English and Greek, light and dark, desktop layout; phone and tablet layouts in Chromium emulation; the states uploading, processing, completed, failed, unavailable, unsupported format and session expired | E2E (46 tests) |
| Accessibility | No violations of the automated axe-core WCAG A/AA rules on 12 pages in both themes (B10) | E2E `10` |
| Installable web app | Manifest and icons; Chromium finds the app installable; the service worker keeps build files only; offline page; update notice and Reload | E2E `11`; `v0.9.0-pwa-update-flow.txt` |
| Configuration | Unsafe production settings stop the API and the worker (B4); `.env` reaches the containers (B9); API documentation off in production (B5) | unit tests named in docs/BUGS_AND_FIXES.md |
| Security | The API records each client's own address behind the web container and Caddy, also when a client forges `X-Forwarded-For` (B2) | unit test; `v0.9.0-docker-institutional.txt` |
| Administration | Member changes check the institution first (B6) | `test_member_update_checks_the_institution_before_changing_anything` |
| Database | Migrations `0001`–`0005`: upgrade, no drift, downgrade to `0003` and upgrade again | `v0.9.0-migrations-config.txt` |
| Deployment | Clean Docker installation and the 24-step acceptance test | `v0.9.0-docker-clean-acceptance.txt` (runs 4 and 6); CI job *Docker* on every push (§8) |
| Deployment | Institutional profile: Caddy with TLS (internal certificate authority for `localhost`), security headers, operational endpoints hidden | `v0.9.0-docker-institutional.txt` |
| Deployment | Upgrade of a Phase 5 installation with its data, using `down` then `up -d` | `v0.9.0-docker-upgrade.txt` |
| Deployment | Running from pre-built images (`AG_BACKEND_IMAGE`, `AG_WEB_IMAGE`, `pull`, `up --no-build`), with a local registry | `v0.9.0-docker-released-images.txt` |
| Versioning | One version (0.9.0) everywhere; the release gate refuses an undated version | `test_release_consistency.py`; `scripts/release.py check` |
| Dependencies | No known vulnerabilities in the 86 locked Python packages or the npm tree | `v0.9.0-dependency-audit.txt`; CI jobs *Python* and *Web* (§8) |
| Dependencies | Dependabot proposes weekly updates; new major versions of Python, Node.js, `@types/node` and TypeScript are excluded | after the rule was added, Dependabot closed its four pull requests for such versions itself (§8) |
| Security | No credentials in the git history: gitleaks v8.28.0 over the whole history finds nothing. Three reviewed findings that are not secrets are ignored by fingerprint | CI job *Security* (§8); `v0.9.0-secret-scan.txt` |
| Continuous integration | The six CI jobs run on GitHub on every push and pull request, and all six pass | §8 |
| Windows app (`desktop/`, docs/WINDOWS_APP.md) | On GitHub's Windows runner, on every push: the installer is built, installed silently for the current user, and the installed app is tested end to end in one-PC mode (setup screen, first administrator with a chosen password, Greek sign-in, Secure and HttpOnly cookies, health with the job queue in PostgreSQL, a scanned Greek and English page read by OCR, backup from the menu, clean exit, second start with the data kept, secrets encrypted with DPAPI), then uninstalled. Start in 8 s (first) and 6 s (later). The Windows extraction sandbox (Job Objects, with OCR) passes its unit tests there | CI job *Windows* (§8); `v0.9.0-windows-ci.txt`; on Linux `v0.9.0-desktop-e2e-linux.txt` |

## 2. Implemented, not fully verified

| Item | What was verified | What was not, and why |
|---|---|---|
| Release workflow (`.github/workflows/release.yml`) | `actionlint` passes. Its steps were run locally: the release checks, the release files with their checksums, image builds, the acceptance test on the built images, and image use from a registry | It runs only when the owner pushes a version tag. Publishing to the GitHub Container Registry and creating the draft release have never run |
| Backup and restore | verified in Phase 5 (restore into an isolated stack, state identical); the scripts did not change | Not repeated with the 0.9.0 Compose files. Keep `AG_DOCKER_SUBNET` distinct when restoring next to a running stack (docs/BACKUP_RESTORE.md) |
| HTTPS with a public certificate | Caddy configuration validated; TLS tested with Caddy's internal certificate authority on `localhost` | Issuing a public certificate needs a public DNS name and ports 80/443 |
| Installing the web app on devices | Chromium's own installability check passes | Not installed on Windows, macOS, Android, iPhone or iPad devices; Firefox and Safari not tested (docs/CROSS_PLATFORM_INSTALLATION.md §C) |
| Accessibility conformance | automated axe-core rules: no violations | No manual audit and no screen-reader testing |
| Release files (source archive, SBOMs, `SHA256SUMS`) | built and checked with `sha256sum -c` | They are attached to a release only by the release workflow |
| Windows app on real PCs | Built, installed and tested end to end on GitHub's Windows Server 2025 runner (§1, §8) | Not tried on a teacher's Windows 10 or 11 PC; SmartScreen's warning for the unsigned installer is not shown on the runner. Not tested: opening a real remote server from the app; an update from one released version to the next (no release exists yet) |

## 3. Partial

| Item | Limit |
|---|---|
| Integrity observations | Experimental: hidden or substituted characters and hidden DOCX text are reported, but there is no PDF rendering comparison |
| Citation and quotation recognition | Rule-based and experimental; unusual citation styles may be missed |
| Academic metadata providers | OpenAlex and Crossref only, metadata only (never matched), off by default; checked live in Phase 5 |
| Single-URL ingestion | Implemented with SSRF protection, off by default, not tested against live web pages |
| Analyses chosen in the upload wizard | The browser requests them after processing. If the page is closed first, the teacher starts them from the report (one click) |
| Document viewer | Shows the extracted text with highlights, not a rendering of the PDF or DOCX page |
| Password recovery | Administrator-issued links only; no e-mail and no self-service |

## 4. Not implemented

* AI-writing detection results (see §5 for why no model can be used).
* Internet, publisher or commercial-corpus matching; translated (Greek↔English) and semantic matching.
* SSO, multi-factor sign-in, LMS integration, e-mail notifications.
* High availability or multi-host deployment.
* Native desktop or mobile packages (App Store, Play Store, installers) and arm64 images. This was a decision:
  the installable web app covers the devices, needs no signing or store accounts, and the platform always
  needs its server (docs/CROSS_PLATFORM_INSTALLATION.md §B).

## 5. Blocked by external factors

| Item | Blocked by | What would unblock it |
|---|---|---|
| English AI-writing detection | Two models failed validation. `aidetect-en 1.0.0` flagged 7.26 % of out-of-distribution human text (limit 5 %). `aidetect-lm-en 2.0.0` (December 2026) flagged only 0.28 % of human text but found 40.3 % of AI text (minimum 50 %), and 3.5 % of 2026 AI essays | Training and test data from current generators, a stronger or supervised detector, and a new untouched test set (docs/AI_DETECTION_EVALUATION.md §7) |
| Greek AI-writing detection | `aidetect-lm-el 2.0.0` (December 2026) failed validation: it flagged 0.37 % of human Greek text but found 26.2 % of AI text (minimum 50 %), and 7.9 % of Greek ChatGPT school answers. No public corpus of Greek student writing exists | Greek student essays collected with consent, AI essays on the same assignments from current models, then a new model and test under the same rules (docs/AI_DETECTION_EVALUATION.md §7) |
| CORE, Europe PMC, arXiv, DOAJ | Not implemented; their hosts are not reachable from the development environment | Network access and an implementation reviewed for terms of use |
| Tests on Firefox, Safari and real devices | Not available in the development environment | Testing on those browsers and devices (docs/CROSS_PLATFORM_INSTALLATION.md §C) |
| Settings only the owner can change | Licence; Actions, rulesets and code-security settings; package visibility; pushing a release tag | §7 |
| Legal review and a data-protection impact assessment | The institution's responsibility; no compliance is claimed | docs/PRIVACY.md §6 |

## 6. Exact commands to verify

Development checks (PostgreSQL 16 with a database `academicguard_test` and Redis are needed for pytest):

```bash
uv sync --frozen --all-groups
```
```bash
.venv/bin/ruff check . && .venv/bin/pytest -q -p no:cacheprovider
```
```bash
cd apps/web && npm ci && npm run typecheck && npm test
```
```bash
python3 scripts/release.py check
```

End-to-end tests against the real stack (environment file as in docs/FRONTEND.md §6):

```bash
cd apps/web && npm run build
```
```bash
E2E_ENV_FILE=/path/to/e2e.env scripts/e2e.sh
```

Docker installation and acceptance test (a `.env` with `POSTGRES_PASSWORD` and `AG_SECRET_KEY` in the
repository root; the test starts its own Compose project `agci` and removes it with its volumes afterwards):

```bash
docker build -f infrastructure/docker/python.Dockerfile -t academicguard-backend:local .
```
```bash
docker build -f infrastructure/docker/web.Dockerfile -t academicguard-web:local .
```
```bash
uv sync --frozen && scripts/docker_acceptance.sh /tmp/academicguard-acceptance
```

Release files of the current commit, with their checksums:

```bash
python3 scripts/release.py assets HEAD /tmp/academicguard-dist && (cd /tmp/academicguard-dist && sha256sum -c SHA256SUMS)
```

## 7. What the owner has to do

1. **Licence**: choose one or keep the code proprietary (docs/GITHUB_RELEASE_GUIDE.md §2).
2. **GitHub settings**: allow Actions; protect the default branch and require the six CI checks; enable
   Dependabot alerts, secret scanning with push protection, and private vulnerability reporting
   (docs/GITHUB_RELEASE_GUIDE.md §2).
3. **First release**, when ready: date the CHANGELOG section, push the tag `v0.9.0`, review the draft release
   that the workflow creates and publish it; then check the visibility of the two container packages
   (docs/GITHUB_RELEASE_GUIDE.md §4). The Windows download link (`releases/latest/download/AcademicGuard-Setup.exe`)
   and the app's auto-updater work only for a published release marked **Latest**. The workflow marks every
   0.x release as a pre-release, so when publishing, clear "Set as a pre-release" and choose "Set as the
   latest release".
4. **Deployment**: follow docs/PRODUCTION_DEPLOYMENT.md on the institution's server, including backups and the
   security checklist, and arrange the legal review of docs/PRIVACY.md §6.
5. **Dependabot pull requests**: six are open (§8). Merge one only when all CI checks are green on it
   (docs/GITHUB_RELEASE_GUIDE.md §1).
6. **Code signing** of the Windows installer (optional): it needs a code-signing certificate bought from a
   certificate authority. Until then Windows SmartScreen warns before the installer runs.

## 8. Continuous integration on GitHub

The CI workflow first ran on GitHub on 2026-12-11. These are the results for each commit, as GitHub's checks
API reports them. The raw record, with times and the annotations of each job, is in
`docs/test-results/v0.9.0-ci-github.txt`.

| Commit | Python | Web | End-to-end | Docker | Security |
|---|---|---|---|---|---|
| `2293fb1` adds the workflows | passed | passed | passed | passed | **failed**: 2 findings, location not printed |
| `6331b45` the scan prints where a finding is | passed | passed | passed | passed | **failed**: the same 2 findings, neither a secret |
| `4120732` ignore list; OCR check inside the image | passed | passed | passed | passed; OCR read Greek and English | **failed**: 1 finding, in the ignore list itself |
| `2abd684` ignore list corrected; retried downloads | passed | passed | passed | passed; OCR read Greek and English | passed |

* **Security.** None of the three findings is a credential. They are a synthetic token in a unit test
  (`apps/web/tests/reset-token.test.ts`), a variable name in `scripts/acceptance_test.py`, and a comment in the
  first `.gitleaksignore` that quoted that line. `.gitleaksignore` lists all three by fingerprint. gitleaks then
  finds nothing in the whole history, in CI and in a local run of the same version (`v0.9.0-secret-scan.txt`).
* **OCR inside the image.** The *Docker* jobs of `4120732` and `2abd684` built the backend image with OCR. It read
  a scanned page with Greek and English lines and no text layer, and reported
  `{"status": "complete", "warnings": ["OCR_APPLIED"], "greek_found": true, "english_found": true}`. The
  24-step acceptance test then passed on those images (`all_passed=True`, 22 records PASS).
* **Warning.** GitHub warns that `actions/cache@v4` targets Node.js 20, which its runners have deprecated. The
  action still runs, on Node.js 24. Dependabot pull request #5 moves it to v6.
* **Dependabot.** Its first run opened ten pull requests. Four proposed new runtime or toolchain generations:
  Node.js 25, Python 3.13, `@types/node` 26 and TypeScript 7. After the `ignore` rule was added, Dependabot
  closed those four itself. Six remain for the owner (§7): #1 `actions/setup-node` 5→7,
  #3 `actions/setup-python` 6→7, #5 `actions/cache` 4→6, #6 `actions/checkout` 5→7, #7 `actions/upload-artifact`
  4→7, and #8 `@playwright/test` 1.63.0→1.65.2. On all six, the Python, Web, End-to-end and Docker checks passed
  (one of the two E2E runs of #7 failed, see the next item). Dependabot rebased #5 onto `2abd684`, and it passes
  all five checks. The other five were tested on older commits (`2293fb1`, or `4120732` for #8), whose ignore list
  was missing or incomplete, so their Security check failed. Comment `@dependabot rebase` on each to test it on
  the current code.
* **A package mirror failed once.** In one E2E run of #7, the step that installs the browser's system libraries
  failed before any test ran, because the runner's apt source `packages.microsoft.com` answered 403. The other
  run of the same commit passed. Steps that only download packages are now retried up to three times
  (`scripts/ci/retry.sh`); tests are never retried.
* **Windows job (added with the Windows app).** It first ran on `584eb00`. It passed from `d3d5f37` on; the
  failures before that, and what each one found, are listed per commit in `v0.9.0-windows-ci.txt`:
  - fixture fonts at a Linux path; `unzip` missing in Git Bash; the installer icon not committed;
  - OCR found no words on Windows, with or without the Job Object: Tesseract could not open its `tsv` config
    file, which a bundled language folder does not have, and printed plain text. TSV is now requested with
    `-c tessedit_create_tsv=1`, and a unit test runs OCR with a language folder without `configs`;
  - the app took 187–198 s to start: `pg_ctl start` returned only when its 180 s timeout ended, because the
    server inherits its output pipes. Its output now goes to a file. Start: 8 s first, 6 s later (`7b6ba2e`).

  On `7b6ba2e` all six jobs passed: Windows unit tests 240 passed, 1 skipped; desktop unit tests 10 passed;
  installer 264,958,451 bytes (unsigned); end to end on the installed app 3 passed.
* **Docker Hub outages.** On `fcd49a3` (Docker job) and `82fd9ec` (Python and End-to-end jobs) Docker Hub answered
  with timeouts and HTTP 500. The service containers of the Python and End-to-end jobs now come from the Docker
  Official Image mirror on Amazon ECR Public (`postgres:16`) and the Valkey project's GitHub registry; the
  Docker job pulls the Compose images with retries first.
* **Not run yet:** the release workflow. It runs only when the owner pushes a version tag (§2).
