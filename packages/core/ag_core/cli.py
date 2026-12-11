"""Operator CLI (``academicguard --help``). Passwords are read interactively or from stdin,
never from command-line arguments (which leak into shell history and process lists)."""

from __future__ import annotations

import getpass
import sys
import uuid

import typer
from sqlalchemy import select

app = typer.Typer(help="AcademicGuard AI administration", no_args_is_help=True)


def _version_callback(value: bool) -> None:
    if value:
        from . import __version__

        typer.echo(f"academicguard {__version__}")
        raise typer.Exit()


@app.callback()
def _main(version: bool = typer.Option(False, "--version", callback=_version_callback, is_eager=True,
                                       help="Show the version and exit.")) -> None:
    """AcademicGuard AI administration"""


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password: ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        typer.echo("Passwords do not match", err=True)
        raise typer.Exit(2)
    return first


@app.command("migrate")
def migrate(revision: str = "head") -> None:
    """Apply database migrations."""
    from alembic import command
    from alembic.config import Config

    cfg = Config("alembic.ini")
    command.upgrade(cfg, revision)


@app.command("create-institution")
def create_institution(name: str = typer.Option(...), slug: str = typer.Option(...)) -> None:
    from .db import session_scope
    from .services import accounts

    with session_scope() as db:
        inst = accounts.create_institution(db, name, slug)
        typer.echo(f"institution created: {inst.id} ({inst.slug})")


@app.command("create-admin")
def create_admin(
    email: str = typer.Option(..., help="Login email"),
    name: str = typer.Option("Administrator", help="Display name"),
    institution: str | None = typer.Option(None, help="Institution slug: also make the user its institution admin"),
    platform_admin: bool = typer.Option(True, help="Grant platform administration (manage institutions/accounts)"),
    password_stdin: bool = typer.Option(False, "--password-stdin", help="Read the password from stdin"),
) -> None:
    """Create an administrator account. Public registration does not exist."""
    from .db import session_scope
    from .errors import AppError
    from .models import Institution, RoleCode
    from .services import accounts

    password = _read_password(password_stdin)
    try:
        with session_scope() as db:
            user = accounts.create_user(db, email, name, password, is_platform_admin=platform_admin)
            if institution:
                inst = db.execute(select(Institution).where(Institution.slug == institution)).scalar_one_or_none()
                if inst is None:
                    typer.echo(f"unknown institution slug: {institution}", err=True)
                    raise typer.Exit(2)
                accounts.add_membership(db, user, inst.id, RoleCode.INSTITUTION_ADMIN)
            typer.echo(f"admin created: {user.id} <{user.email}>")
    except AppError as exc:
        typer.echo(f"error: {exc.code}: {exc.message} {exc.details or ''}", err=True)
        raise typer.Exit(1) from None


@app.command("reset-password")
def reset_password(email: str = typer.Option(..., help="E-mail address of the account"),
                   base_url: str = typer.Option("", help="Public address of the site, e.g. https://ag.example.edu; "
                                                         "without it only the path is printed")) -> None:
    """Issue a single-use password-reset link (also for platform administrators). Nothing is e-mailed: give
    the link to the person through a channel you trust. Their sessions end when they set the new password."""
    from .db import SessionLocal
    from .errors import NotFound
    from .services import password_reset

    db = SessionLocal()
    try:
        try:
            link = password_reset.issue_for_email(db, email)
        except NotFound as exc:
            typer.echo(exc.message, err=True)
            raise typer.Exit(1) from exc
        db.commit()
    finally:
        db.close()
    typer.echo(f"{base_url.rstrip('/')}{link.path}")
    typer.echo(f"Valid until {link.expires_at.isoformat(timespec='minutes')} (single use).", err=True)


@app.command("recover-jobs")
def recover_jobs() -> None:
    """Re-queue jobs orphaned by stopped workers and re-dispatch queued jobs."""
    from .db import session_scope
    from .dispatch import dispatch_job
    from .services.jobs import recover_stale_jobs

    with session_scope() as db:
        result = recover_stale_jobs(db)
    for job_id in dict.fromkeys(result["requeued"] + result["redispatch"]):
        dispatch_job(job_id)
    typer.echo({k: len(v) for k, v in result.items()})


@app.command("apply-retention")
def apply_retention() -> None:
    from .db import session_scope
    from .services import documents, repositories

    with session_scope() as db:
        deleted = documents.apply_retention(db)
    with session_scope() as db:
        sources = repositories.apply_repository_retention(db)
    purged = documents.purge_storage()
    typer.echo(f"deleted documents: {len(deleted)}; deleted repository sources: {len(sources)}; "
               f"purged storage objects: {purged}")


@app.command("purge-storage")
def purge_storage() -> None:
    from .services import documents

    typer.echo(f"purged storage objects: {documents.purge_storage()}")


@app.command("delete-document")
def delete_document(document_id: uuid.UUID) -> None:
    """Operator-initiated permanent deletion (e.g. a data-subject request)."""
    from .db import session_scope
    from .services import documents

    with session_scope() as db:
        keys = documents.delete_document(db, None, document_id, reason="operator_request")
    documents.purge_storage(keys)
    typer.echo(f"deleted document {document_id}")


@app.command("import-sources")
def import_sources(
    repository_id: uuid.UUID = typer.Option(..., help="target repository"),
    directory: str = typer.Option(..., help="directory with PDF/DOCX/TXT/RTF files (not recursive)"),
    as_user: str = typer.Option(..., "--as-user", help="e-mail of the member performing the import"),
    manifest: str | None = typer.Option(None, help="optional JSON-lines file: {\"file\": name, \"title\": ..., "
                                                   "\"author\": ..., \"url\": ..., \"publication_date\": ..., "
                                                   "\"license\": ..., \"source_kind\": ...}"),
) -> None:
    """Batch-add source files to a repository with the same validation, sandboxed extraction,
    authorization and duplicate detection as the upload API. Metadata comes only from the manifest."""
    import json
    from pathlib import Path

    from .authz import load_principal
    from .db import session_scope
    from .dispatch import dispatch_job
    from .errors import AppError
    from .models import User
    from .services import repositories
    from .storage import get_storage

    meta_by_file: dict[str, dict] = {}
    if manifest:
        for line in Path(manifest).read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                meta_by_file[str(row.pop("file"))] = row
    root = Path(directory)
    files = sorted(f for f in root.iterdir() if f.is_file() and not f.is_symlink())
    ok = failed = 0
    for f in files:
        try:
            with session_scope() as db:
                user = db.execute(select(User).where(User.email == as_user.lower())).scalar_one_or_none()
                if user is None:
                    typer.echo("unknown user", err=True)
                    raise typer.Exit(2)
                p = load_principal(db, user)
                fields = {k: v for k, v in meta_by_file.get(f.name, {}).items()
                          if k in ("title", "author", "url", "doi", "publication_date", "license",
                                   "original_language", "source_kind")}
                meta = repositories.SourceMetadata(**fields)
                with f.open("rb") as fh, get_storage().stage_stream(iter(lambda: fh.read(1 << 16), b""),
                                                                   max_bytes=_max_upload()) as staged:
                    res = repositories.add_source_file(db, p, repository_id, staged, filename=f.name,
                                                       declared_mime=None, meta=meta)
                job_id = res.job.id if res.job else None
            if job_id:
                dispatch_job(job_id)
            ok += 1
            typer.echo(f"added {f.name}")
        except AppError as exc:
            failed += 1
            typer.echo(f"skipped {f.name}: {exc.code}", err=True)
    typer.echo(f"added: {ok}; skipped: {failed}")


def _max_upload() -> int:
    from .config import get_settings

    return get_settings().max_upload_bytes


if __name__ == "__main__":
    app()


@app.command("register-ai-model")
def register_ai_model(
    artifact: str = typer.Option(..., help="artifact file name inside AG_AI_MODEL_DIR"),
    evaluation: str = typer.Option(..., help="evaluation report JSON written by ml/pipeline/evaluate.py"),
) -> None:
    """Register an AI-writing model. It becomes 'validated' (and runs) only for languages whose
    pre-registered evaluation criteria all passed for exactly this artifact."""
    import json
    from pathlib import Path

    from ag_ai_detection.model import ModelLoadError

    from .db import session_scope
    from .errors import AppError
    from .services.ai_writing import register_model

    report = json.loads(Path(evaluation).read_text(encoding="utf-8"))
    try:
        with session_scope() as db:
            e = register_model(db, artifact, report)
            typer.echo(f"{e.name} {e.version}: status={e.status} languages={','.join(e.languages)}")
    except AppError as exc:
        typer.echo(f"error: {exc.code}: {exc.message}", err=True)
        raise typer.Exit(1) from None
    except ModelLoadError as exc:
        typer.echo(f"error: {exc.code}", err=True)
        raise typer.Exit(1) from None


@app.command("withdraw-ai-model")
def withdraw_ai_model(name: str = typer.Option(...), version: str = typer.Option(...)) -> None:
    """Withdraw an AI-writing model: it stops being used immediately."""
    from .db import session_scope
    from .services.ai_writing import withdraw_model

    with session_scope() as db:
        e = withdraw_model(db, name, version)
        typer.echo(f"{e.name} {e.version}: status={e.status}")
