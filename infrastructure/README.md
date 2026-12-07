# infrastructure

* `docker/python.Dockerfile`: one image for the API, the Celery worker and beat. Build arg `INSTALL_OCR`
  (default `true`) adds Tesseract with Greek and English data.
* `docker/web.Dockerfile`: the Next.js standalone build. Build arg `AG_API_ORIGIN` (default
  `http://api:8000`) is the API that `/api/*` is proxied to.
* `../docker-compose.yml`: the local full stack (see docs/ENVIRONMENT.md §4).
