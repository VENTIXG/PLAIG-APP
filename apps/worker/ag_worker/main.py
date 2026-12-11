"""Worker entry point: ``celery -A ag_worker.main worker --loglevel INFO`` (add ``-B`` or run
``celery -A ag_worker.main beat`` separately for periodic maintenance)."""

from ag_core.config import get_settings
from ag_core.logging import configure_logging
from ag_core.queue import celery_app

from . import tasks  # noqa: F401 - registers tasks

configure_logging()
get_settings().validate_startup()  # refuse to start without a server secret or with unsafe settings

app = celery_app
