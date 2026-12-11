"""AcademicGuard core: configuration, database, authentication, authorization and services."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version

try:
    __version__ = _version("academicguard")
except PackageNotFoundError:  # a source tree without the project installed (uv sync installs it)
    __version__ = "0.0.0+unknown"
