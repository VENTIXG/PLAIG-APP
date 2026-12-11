#!/usr/bin/env python3
"""Release helper (standard library only). Used by .github/workflows/ci.yml and release.yml; runs locally too.

  python3 scripts/release.py check            # every version string agrees; CHANGELOG has a section for it
  python3 scripts/release.py check v0.9.0     # ... and the tag is v<version> and the section is dated
  python3 scripts/release.py notes 0.9.0      # release notes: the CHANGELOG section plus platforms and
                                              # verification (--backend-image/--web-image add image digests)
  python3 scripts/release.py assets HEAD dist # dist/: source archive, CycloneDX SBOMs and SHA256SUMS

`assets` needs git, uv and npm (the web SBOM is read from apps/web/node_modules: run `npm ci` first).
It produces only files built from the repository at REF; it never uploads anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEMVER = r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?"
SECTION = re.compile(rf"^## \[(?P<version>{SEMVER})\] - (?P<date>\d{{4}}-\d{{2}}-\d{{2}}|unreleased)\s*$", re.M)


class ReleaseError(Exception):
    pass


def versions() -> dict[str, str | None]:
    """Every place that states the product version."""
    lock = json.loads((ROOT / "apps/web/package-lock.json").read_text())
    uv_lock = tomllib.loads((ROOT / "uv.lock").read_text())
    desktop_lock = json.loads((ROOT / "desktop/package-lock.json").read_text())
    schema = re.search(r"API version (\S+?)\.?$", (ROOT / "apps/web/lib/api-schema.ts").read_text(), re.M)
    return {
        "pyproject.toml": tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"],
        "apps/web/package.json": json.loads((ROOT / "apps/web/package.json").read_text())["version"],
        "apps/web/package-lock.json": lock.get("version"),
        "apps/web/package-lock.json packages['']": lock.get("packages", {}).get("", {}).get("version"),
        "uv.lock": next((p["version"] for p in uv_lock.get("package", []) if p["name"] == "academicguard"), None),
        "apps/web/lib/api-schema.ts (npm run gen:api)": schema.group(1) if schema else None,
        "desktop/package.json": json.loads((ROOT / "desktop/package.json").read_text())["version"],
        "desktop/package-lock.json": desktop_lock.get("version"),
    }


def changelog_sections() -> dict[str, str]:
    return {m["version"]: m["date"] for m in SECTION.finditer((ROOT / "CHANGELOG.md").read_text())}


def check(tag: str | None) -> str:
    found = versions()
    distinct = set(found.values())
    if len(distinct) != 1 or None in distinct:
        raise ReleaseError("version strings disagree:\n" + "\n".join(f"  {k}: {v}" for k, v in found.items()))
    version = distinct.pop()
    assert version is not None
    if not re.fullmatch(SEMVER, version):
        raise ReleaseError(f"{version!r} is not a semantic version")
    date = changelog_sections().get(version)
    if date is None:
        raise ReleaseError(f"CHANGELOG.md has no '## [{version}] - <date>' section")
    if tag is not None:
        if tag != f"v{version}":
            raise ReleaseError(f"tag {tag} does not match the version in the repository (v{version})")
        if date == "unreleased":
            raise ReleaseError(f"CHANGELOG.md section [{version}] is still marked 'unreleased': date it first")
    return version


def notes(version: str) -> str:
    text = (ROOT / "CHANGELOG.md").read_text()
    starts = [m for m in SECTION.finditer(text)]
    for i, m in enumerate(starts):
        if m["version"] == version:
            end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
            # stop at the link references at the end of the file, if any
            body = re.split(r"^\[[^\]]+\]: ", text[m.end():end], maxsplit=1, flags=re.M)[0]
            return body.strip() + "\n"
    raise ReleaseError(f"CHANGELOG.md has no section for {version}")


PLATFORMS = """\
## Platforms

* **Server** (API, worker, scheduler, web front end): Linux x86-64 with Docker Engine and Docker Compose v2,
  from the container images below or built from the source archive (`docker compose up --build`).
* **Web app** for teachers and administrators: opened in a current web browser from your own installation,
  and installable as a web app (PWA) where the browser supports it. The browsers and devices that the
  automated tests cover, and those they do not, are listed in docs/CROSS_PLATFORM_INSTALLATION.md.

No native desktop or mobile packages and no linux/arm64 images are published. The web app needs a
connection to the institution's server: analyses never run on the device. Installation per platform:
docs/CROSS_PLATFORM_INSTALLATION.md. Production deployment: docs/PRODUCTION_DEPLOYMENT.md.
"""


def release_notes(version: str, backend_image: str | None = None, web_image: str | None = None) -> str:
    parts = [notes(version), PLATFORMS]
    if backend_image and web_image:
        parts.append(
            "## Container images (linux/amd64)\n\n"
            "Built by the release workflow, acceptance-tested with Docker Compose, then published:\n\n"
            f"```\n{backend_image}\n{web_image}\n```\n\n"
            "To run them instead of building locally, set in `.env`\n\n"
            f"```\nAG_BACKEND_IMAGE={backend_image}\nAG_WEB_IMAGE={web_image}\n```\n\n"
            "and run `docker compose pull` and `docker compose up -d --no-build` "
            "(details in docs/PRODUCTION_DEPLOYMENT.md).\n"
        )
    parts.append(
        "## Verify the downloads\n\n"
        "```\nsha256sum -c SHA256SUMS\n```\n\n"
        f"`academicguard-{version}-source.tar.gz` is `git archive` of the tagged commit. The two `*.cdx.json` files "
        "are CycloneDX software bills of materials of the production Python and web dependencies.\n"
    )
    return "\n".join(parts)


def _run(cmd: list[str], cwd: Path = ROOT, out: Path | None = None) -> None:
    if out is None:
        proc = subprocess.run(cmd, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    else:
        with out.open("wb") as fh:
            proc = subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise ReleaseError(f"{' '.join(cmd)} failed:\n{proc.stderr.decode(errors='replace')[-2000:]}")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def assets(ref: str, outdir: Path) -> list[Path]:
    version = check(None)
    outdir.mkdir(parents=True, exist_ok=True)
    if any(outdir.iterdir()):
        raise ReleaseError(f"{outdir} is not empty")
    stem = f"academicguard-{version}"
    files = [outdir / f"{stem}-source.tar.gz", outdir / f"{stem}-python-sbom.cdx.json",
             outdir / f"{stem}-web-sbom.cdx.json"]
    _run(["git", "archive", "--format=tar.gz", f"--prefix={stem}/", "-o", str(files[0]), ref])
    _run(["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--format", "cyclonedx1.5",
          "--preview-features", "sbom-export", "-o", str(files[1])])
    _run(["npm", "sbom", "--omit", "dev", "--sbom-format", "cyclonedx"], cwd=ROOT / "apps/web", out=files[2])
    for f in files[1:]:
        json.loads(f.read_text())  # a truncated or empty SBOM must not be published
    sums = outdir / "SHA256SUMS"
    sums.write_text("".join(f"{sha256(f)}  {f.name}\n" for f in sorted(files)))
    return [*files, sums]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="verify the version strings (and a release tag)")
    c.add_argument("tag", nargs="?")
    n = sub.add_parser("notes", help="print the release notes of a version")
    n.add_argument("version")
    n.add_argument("--backend-image", help="published backend image reference (with digest)")
    n.add_argument("--web-image", help="published web image reference (with digest)")
    a = sub.add_parser("assets", help="build the release files into an empty directory")
    a.add_argument("ref")
    a.add_argument("outdir", type=Path)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "check":
            version = check(args.tag)
            print(f"version {version}: consistent" + (f"; tag {args.tag} matches" if args.tag else ""))
        elif args.cmd == "notes":
            sys.stdout.write(release_notes(args.version, args.backend_image, args.web_image))
        else:
            for f in assets(args.ref, args.outdir):
                print(f"{f}  ({f.stat().st_size} bytes)")
    except ReleaseError as exc:
        print(f"release check failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
