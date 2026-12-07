"""Streaming ``multipart/form-data`` reception.

Starlette's form parser buffers the whole body before the handler runs. Here the body is
parsed incrementally: the single file part is hashed and written to private staging storage
chunk by chunk, and the request is aborted as soon as the size limit is exceeded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ag_core.errors import PayloadTooLarge, ValidationFailed
from ag_core.storage import StagedFile, StagingWriter, get_storage
from fastapi import Request
from python_multipart.multipart import MultipartParser, parse_options_header

MAX_FIELDS = 12
MAX_FIELD_BYTES = 2048
MULTIPART_OVERHEAD = 64 * 1024


@dataclass
class ReceivedUpload:
    staged: StagedFile
    filename: str | None
    content_type: str | None
    fields: dict[str, str] = field(default_factory=dict)
    _writer: StagingWriter | None = None

    def discard(self) -> None:
        if self._writer is not None:
            self._writer.discard()


async def receive_upload(request: Request, max_bytes: int, file_field: str = "file") -> ReceivedUpload:
    content_type = request.headers.get("content-type", "")
    ctype, params = parse_options_header(content_type)
    if ctype != b"multipart/form-data" or b"boundary" not in params:
        raise ValidationFailed("expected multipart/form-data with a 'file' part", code="INVALID_UPLOAD")
    declared_len = request.headers.get("content-length")
    if declared_len and declared_len.isdigit() and int(declared_len) > max_bytes + MULTIPART_OVERHEAD:
        raise PayloadTooLarge(details={"max_bytes": max_bytes})

    storage = get_storage()
    state: dict = {"headers": {}, "field": None, "value": bytearray(), "is_file": False, "hname": bytearray(),
                   "hvalue": bytearray()}
    fields: dict[str, str] = {}
    files: list[tuple[str | None, str | None]] = []
    writer: StagingWriter | None = None
    errors: list[Exception] = []

    def on_part_begin() -> None:
        state.update(headers={}, field=None, value=bytearray(), is_file=False)

    def on_header_field(data: bytes, start: int, end: int) -> None:
        state["hname"] += data[start:end]

    def on_header_value(data: bytes, start: int, end: int) -> None:
        state["hvalue"] += data[start:end]

    def on_header_end() -> None:
        state["headers"][bytes(state["hname"]).decode("latin-1").lower()] = bytes(state["hvalue"])
        state["hname"] = bytearray()
        state["hvalue"] = bytearray()

    def on_headers_finished() -> None:
        nonlocal writer
        disp, dparams = parse_options_header(state["headers"].get("content-disposition", b""))
        name = dparams.get(b"name", b"").decode("utf-8", "replace")
        state["field"] = name
        if b"filename" in dparams or b"filename*" in dparams:
            if name != file_field or writer is not None:
                errors.append(ValidationFailed("exactly one file part named 'file' is allowed",
                                               code="INVALID_UPLOAD"))
                return
            raw = dparams.get(b"filename") or b""
            filename = raw.decode("utf-8", "replace")
            part_ctype = state["headers"].get("content-type", b"").decode("latin-1") or None
            files.append((filename, part_ctype))
            state["is_file"] = True
            writer = storage.staging_writer(max_bytes)

    def on_part_data(data: bytes, start: int, end: int) -> None:
        if errors:
            return
        chunk = data[start:end]
        if state["is_file"]:
            try:
                writer.write(chunk)  # type: ignore[union-attr]
            except PayloadTooLarge as exc:
                errors.append(exc)
        else:
            state["value"] += chunk
            if len(state["value"]) > MAX_FIELD_BYTES:
                errors.append(ValidationFailed("form field too large", code="INVALID_UPLOAD"))

    def on_part_end() -> None:
        if not state["is_file"] and state["field"]:
            if len(fields) >= MAX_FIELDS:
                errors.append(ValidationFailed("too many form fields", code="INVALID_UPLOAD"))
                return
            fields[state["field"]] = bytes(state["value"]).decode("utf-8", "replace")

    parser = MultipartParser(params[b"boundary"], {
        "on_part_begin": on_part_begin, "on_part_data": on_part_data, "on_part_end": on_part_end,
        "on_header_field": on_header_field, "on_header_value": on_header_value, "on_header_end": on_header_end,
        "on_headers_finished": on_headers_finished,
    })
    received = 0
    try:
        async for chunk in request.stream():
            received += len(chunk)
            if received > max_bytes + MULTIPART_OVERHEAD:
                raise PayloadTooLarge(details={"max_bytes": max_bytes})
            parser.write(chunk)
            if errors:
                raise errors[0]
        parser.finalize()
        if errors:
            raise errors[0]
        if writer is None:
            raise ValidationFailed("no file part named 'file' was provided", code="INVALID_UPLOAD")
        staged = writer.finish()
    except Exception:
        if writer is not None:
            writer.discard()
        raise
    filename, part_ctype = files[0]
    return ReceivedUpload(staged, filename, part_ctype, fields, writer)
