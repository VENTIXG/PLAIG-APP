# GitHub: continuous integration, versions and releases

This guide is for the repository owner and maintainers. It explains what runs automatically on GitHub, the
settings that only the owner can change, how versions are numbered and how to publish a release. Every
command is copied from the files in `.github/` and `scripts/`.

## 1. What runs automatically

| Workflow | When | What it does |
|---|---|---|
| **CI** (`.github/workflows/ci.yml`) | every push to any branch, every pull request, manually ("Run workflow"), and as the first stage of every release | six jobs, listed below. A red job blocks the release. |
| **Release** (`.github/workflows/release.yml`) | when a tag `v<version>` is pushed (for example `v0.9.0`) | runs the whole CI again, checks the version, builds and acceptance-tests the container images, publishes them, and creates a **draft** GitHub release |
| **Dependabot** (`.github/dependabot.yml`) | weekly | opens pull requests that update the locked Python and npm packages, the Docker base images and the GitHub Actions; each pull request runs the full CI; nothing is merged automatically. New major versions of Python, Node.js, `@types/node` and TypeScript are not proposed (see below) |

CI jobs (nothing is mocked; the passwords in the workflow belong to throw-away service containers):

| Job | Checks |
|---|---|
| Python | version strings agree (`scripts/release.py check`), `ruff check .`, migrations (upgrade to head, `alembic check` for model drift, downgrade to 0003, upgrade again), the whole pytest suite on PostgreSQL 16 and Valkey with real Celery workers and Tesseract OCR (Greek and English data), `pip-audit` of every locked Python package |
| Web | `npm ci`, `npm run typecheck`, Vitest, `next build`, `npm audit --omit=dev --audit-level=high` |
| End-to-end | the web API types match the backend (`npm run gen:api` leaves no difference), then `scripts/e2e.sh`: the Playwright suite in Chromium (desktop, phone and tablet viewports) against the real API, worker, database and built web app |
| Docker | the release files can be built (`scripts/release.py assets`), both Compose profiles and the Caddyfile are valid, the production images build (with OCR), the backend image reads a scanned Greek and English page with OCR (`AG_REQUIRE_OCR=1`), and `scripts/docker_acceptance.sh` runs the 24-step acceptance test through the web origin |
| Windows | on GitHub's Windows runner: the Python unit tests (the Windows extraction sandbox with Job Objects, and OCR), the desktop unit tests, the runtime bundle (Python, backend, PostgreSQL 17, Tesseract, web), the NSIS installer, a silent install, the Playwright end-to-end test of the **installed** app in one-PC mode, and a silent uninstall. The installer, `latest.yml` and `runtime.json` are kept as the artifact `academicguard-windows` for 14 days; the release workflow attaches the installer of the tagged commit |
| Security | `gitleaks` scans the **whole git history** for committed credentials (`.gitleaks.toml`). Findings reviewed as not secrets are listed by fingerprint in `.gitleaksignore`. On a finding, the log shows where it is, never the value |

When a step fails, `scripts/ci/step.sh` repeats the last 60 lines of its output as an error annotation on the
commit, so the reason is visible on the pull request without opening the log. The Docker job also adds notices
with the OCR check and the acceptance results. The two steps that only download packages (the OCR engine in the
Python job, the Playwright browser in the End-to-end job) are repeated up to three times, 30 seconds apart, if a
package mirror fails (`scripts/ci/retry.sh`); this was added after a runner's apt mirror answered 403 once. Tests
are never repeated: a failing test fails the run. Failed E2E and Docker runs also
keep their logs as a downloadable artifact for 7 days (synthetic test data only).

**Dependabot pull requests.** Treat each one as an ordinary change: merge it only when all six CI checks are
green, after reading the updated package's release notes. A new major version of a GitHub Action can change how
it behaves. The CI run on the pull request shows whether the CI workflow still works; the release workflow runs
only for a tag, so the next release is the first to use the new version there. A pull request is tested
against the default branch as it was when the pull request was opened or last updated: if the branch has changed
since, comment `@dependabot rebase` on it, and CI runs again on the current code. The runtimes are changed on
purpose, not by the weekly bot: the project stays on Python 3.12 and on the Node.js 22 LTS line (with
`@types/node` 22 to match) until the owner decides to move. Moving means changing, together, `pyproject.toml`,
`infrastructure/docker/python.Dockerfile` or `web.Dockerfile`, `PYTHON_VERSION` or `NODE_VERSION` in both
workflows, and the documentation, and then running the full CI. When this rule was added, Dependabot closed its
four open pull requests for such versions by itself, within seconds of the push.

Cost: GitHub-hosted runners are free for public repositories. If the repository is made private, the
minutes count against the account's included Actions minutes (a full CI run uses roughly the sum of the job
durations shown on the run page).

## 2. Settings only the owner can change (manual steps)

These cannot be set from the repository files. All are free for public repositories.

1. **License.** The repository has no licence file, so others may not reuse the code. Choose one (or keep it
   proprietary), add `LICENSE`, and update `license` in `pyproject.toml` (currently "Proprietary") and
   `README.md`. This is the owner's decision; nothing in the release tooling depends on it.
2. **Settings > Actions > General**: allow GitHub Actions. "Workflow permissions" can stay *Read repository
   contents*: each workflow asks for the extra permissions it needs (`packages: write` and `contents: write`
   only in the release jobs).
3. **Settings > Rules > Rulesets** (or Branches > branch protection) for the default branch: require a pull
   request and the six CI status checks before merging (their names start with *Python ·*, *Web ·*,
   *End-to-end ·*, *Docker ·*, *Security ·* and *Windows ·*).
4. **Settings > Code security**: enable Dependabot alerts and Dependabot security updates, secret scanning and
   push protection, and **private vulnerability reporting** (`.github/SECURITY.md` sends reporters there).
   Optionally enable CodeQL "Default setup" for Python and JavaScript/TypeScript.
5. **Default branch.** The default branch is currently `claude/eloquent-ride-hp76as`. You may rename it (for
   example to `main`) under Settings > Branches; the workflows run on every branch, so they need no change.
6. **Container images.** The first release creates the packages `academicguard-backend` and `academicguard-web`
   under the owner's account (Profile > Packages). Check their visibility: make them public if servers should
   pull them without signing in, and confirm they are linked to this repository.

## 3. Version numbers

The project uses [Semantic Versioning](https://semver.org/) with tags `v<version>`. Versions below 1.0.0 are
pilot releases: interfaces may change between minor versions, and the release workflow marks them as
*pre-release* on GitHub. One version number is used everywhere; `scripts/release.py check` and
`tests/unit/test_release_consistency.py` fail if any of these differ:

| File | How to change it |
|---|---|
| `pyproject.toml` (`version`) and `uv.lock` | edit `pyproject.toml`, then `uv lock` |
| `apps/web/package.json` and `package-lock.json` | `cd apps/web && npm version 0.9.1 --no-git-tag-version` |
| `apps/web/lib/api-schema.ts` (header) | `cd apps/web && npm run gen:api` |
| `desktop/package.json` and `package-lock.json` (Windows app) | `cd desktop && npm version 0.9.1 --no-git-tag-version` |
| `CHANGELOG.md` | add a section `## [0.9.1] - unreleased` at the top |

The API (`/system/about`), the worker, the CLI (`academicguard --version`) and the web app read the version
from these files at build time; nothing else needs editing.

## 4. Publishing a release

```bash
git switch <default branch> && git pull
```

1. In `CHANGELOG.md`, replace `unreleased` in the version's heading with today's date, for example
   `## [0.9.0] - 2026-12-15`, and complete the notes. Commit and push, then wait until CI is green.
2. Check locally that the tag will be accepted:

```bash
python3 scripts/release.py check v0.9.0
```

3. Create and push the tag:

```bash
git tag -a v0.9.0 -m "AcademicGuard 0.9.0"
```

```bash
git push origin v0.9.0
```

4. Open the **Actions** tab and follow the *Release* run. It runs CI, then *Tag, version and changelog agree*,
   *Images · build, acceptance test, publish* and *Draft GitHub release*.
5. Open **Releases**, review the draft (notes, the six files, the image references with their digests) and
   choose **Publish release**. The six files are the source archive, two SBOMs, `AcademicGuard-Setup.exe`,
   `latest.yml` and `SHA256SUMS`. For the Windows download link
   (`releases/latest/download/AcademicGuard-Setup.exe`) and the auto-updater of installed Windows apps, the
   release must be the **Latest** one: clear *Set as a pre-release* (set automatically for 0.x versions) and
   choose *Set as the latest release*. A pre-release can be published for pilot testers first. The link and
   the updater then keep pointing at the previous *Latest* release.

The workflow never replaces anything that exists: it stops if images with that version are already in the
registry, and `gh release create` fails if a release for the tag exists.

### If the release workflow fails

* **Before the images job finished** (CI, version check or acceptance test failed): nothing was published.
  Fix the problem on the default branch, then move the tag to the fixed commit:

```bash
git push origin :refs/tags/v0.9.0
```

```bash
git tag -d v0.9.0
```

  and repeat step 3 from the fixed commit.
* **After the images were published** but the draft release failed: do not move the tag. Re-run only the
  failed job from the run page (*Re-run failed jobs*); if it cannot succeed, publish a new patch version.
* A published version is never re-used. To withdraw a broken release, mark it as such in its notes and
  publish a fixed patch version.

## 5. What a release contains

| File | Contents |
|---|---|
| `academicguard-<version>-source.tar.gz` | `git archive` of the tagged commit (everything needed to build and deploy) |
| `academicguard-<version>-python-sbom.cdx.json` | CycloneDX bill of materials of the production Python dependencies (`uv export --format cyclonedx1.5`) |
| `academicguard-<version>-web-sbom.cdx.json` | CycloneDX bill of materials of the production npm dependencies (`npm sbom`) |
| `SHA256SUMS` | SHA-256 of the three files; verify with `sha256sum -c SHA256SUMS` |
| Container images | `ghcr.io/<owner>/academicguard-backend:<version>` and `ghcr.io/<owner>/academicguard-web:<version>`, linux/amd64; the release notes give them with their digests |

The same files can be built locally from a clean checkout of the tag (needs git, uv and npm):

```bash
(cd apps/web && npm ci) && python3 scripts/release.py assets v0.9.0 dist/
```

GitHub also attaches "Source code" archives to every release automatically; they are generated by GitHub
and are not covered by `SHA256SUMS`.

No native desktop or mobile packages are built: the product is a server application used through the
browser, and it can be installed as a web app (docs/CROSS_PLATFORM_INSTALLATION.md). GitHub Pages is not
used: it serves static files only and cannot run the API, the worker or the database.

## 6. Verification status

What was executed for version 0.9.0, and what was not, is recorded in docs/TEST_RESULTS.md §v0.9.0 and
docs/FINAL_PROJECT_STATUS.md. The release workflow runs for the first time when the first tag is pushed.
