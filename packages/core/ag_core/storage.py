"""Abstract binary storage with a local-filesystem implementation.

Original uploaded files are written once and never modified. Keys are opaque server-generated
identifiers; user-supplied filenames never reach the filesystem. An object-storage adapter
(S3-compatible) can implement the same interface in a later phase.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import uuid
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO

from .config import get_settings
from .errors import PayloadTooLarge


@dataclass
class StagedFile:
    """A fully received upload in temporary storage, not yet committed."""

    path: str
    size: int
    sha256: str


class StagingWriter:
    """Incremental writer for a streamed upload: hashes and size-checks every chunk and aborts
    as soon as the limit is exceeded. Always call ``discard()`` when done with the file."""

    def __init__(self, directory: str, max_bytes: int) -> None:
        fd, self.path = tempfile.mkstemp(prefix="upload-", dir=directory)
        self._fh = os.fdopen(fd, "wb")
        self._digest = hashlib.sha256()
        self.size = 0
        self.max_bytes = max_bytes

    def write(self, chunk: bytes) -> None:
        self.size += len(chunk)
        if self.size > self.max_bytes:
            raise PayloadTooLarge(details={"max_bytes": self.max_bytes})
        self._digest.update(chunk)
        self._fh.write(chunk)

    def finish(self) -> StagedFile:
        self._fh.close()
        return StagedFile(self.path, self.size, self._digest.hexdigest())

    def discard(self) -> None:
        if not self._fh.closed:
            self._fh.close()
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass


class StorageBackend(ABC):
    @abstractmethod
    def put_file(self, staged: StagedFile, *, prefix: str = "originals") -> str: ...

    @abstractmethod
    def open(self, key: str) -> BinaryIO: ...

    @abstractmethod
    def local_path(self, key: str) -> str:
        """Return a local filesystem path for processing (may download for remote backends)."""

    @abstractmethod
    def delete(self, key: str) -> bool: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    @abstractmethod
    def staging_dir(self) -> str: ...

    @contextmanager
    def stage_stream(self, chunks: Iterator[bytes], max_bytes: int) -> Iterator[StagedFile]:
        """Stream ``chunks`` into a private temp file, hashing as we go and aborting as soon as
        ``max_bytes`` is exceeded. The temp file is removed when the context exits."""
        writer = self.staging_writer(max_bytes)
        try:
            for chunk in chunks:
                writer.write(chunk)
            yield writer.finish()
        finally:
            writer.discard()

    def staging_writer(self, max_bytes: int) -> StagingWriter:
        return StagingWriter(self.staging_dir(), max_bytes)


class LocalFileStorage(StorageBackend):
    def __init__(self, root: str) -> None:
        self.root = os.path.abspath(root)
        os.makedirs(os.path.join(self.root, "tmp"), mode=0o700, exist_ok=True)

    def _path(self, key: str) -> str:
        # "\\" and ":" are path syntax on Windows (separators, drives, alternate data streams); keys never use them
        if not key or key.startswith("/") or ".." in key.split("/") or "\\" in key or ":" in key:
            raise ValueError("invalid storage key")
        path = os.path.abspath(os.path.join(self.root, key))
        if not path.startswith(self.root + os.sep):
            raise ValueError("invalid storage key")
        return path

    def staging_dir(self) -> str:
        return os.path.join(self.root, "tmp")

    def put_file(self, staged: StagedFile, *, prefix: str = "originals") -> str:
        oid = uuid.uuid4().hex
        key = f"{prefix}/{oid[:2]}/{oid}"
        dest = self._path(key)
        os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
        tmp_dest = dest + ".partial"
        shutil.copyfile(staged.path, tmp_dest)
        os.chmod(tmp_dest, 0o400)  # originals are immutable
        os.replace(tmp_dest, dest)
        return key

    def open(self, key: str) -> BinaryIO:
        return open(self._path(key), "rb")  # noqa: SIM115 - caller closes

    def local_path(self, key: str) -> str:
        return self._path(key)

    def delete(self, key: str) -> bool:
        path = self._path(key)
        try:
            os.chmod(path, 0o600)
            os.remove(path)
            return True
        except FileNotFoundError:
            return False

    def exists(self, key: str) -> bool:
        return os.path.exists(self._path(key))


_storage: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage
    if _storage is None:
        _storage = LocalFileStorage(get_settings().storage_root)
    return _storage


def set_storage(storage: StorageBackend | None) -> None:
    global _storage
    _storage = storage


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
