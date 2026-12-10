# Dependencies and licences (Phase 5 inventory)

Generated on 2026-12-10 from installed package metadata, not from memory. Full lists:
`docs/test-results/phase5-licenses-python.csv` (pip-licenses over the project virtualenv) and
`docs/test-results/phase5-licenses-js-production.csv` (licence fields of the non-dev entries in
`apps/web/package-lock.json`). Vulnerability audit: `docs/test-results/phase5-dependency-audit.txt` —
**no known vulnerabilities** in Python production (64) or all (86) packages (pip-audit), **0** in npm
production or full trees (npm audit).

This is an engineering inventory, **not legal advice**. A legal review of the distribution is required
before an institution redistributes or offers the software as a service.

## Items that need legal review

| Component | Licence | Where | Note |
|---|---|---|---|
| psycopg / psycopg-binary 3.3.9 | LGPL-3.0-only | API, worker | Used unmodified as a dynamically loaded library. The binary wheel bundles libpq/OpenSSL with their own licences |
| sharp / libvips (`@img/*`) | Apache-2.0 / LGPL-3.0-or-later | Next.js image optimisation (optional dependency of `next`) | The app does not use `next/image` optimisation; libvips is loaded dynamically |
| pypdfium2 5.15.2 | BSD-3 / Apache-2.0 + bundled PDFium dependency licences | extraction sandbox | Bundles PDFium binaries |
| regex 2026.12.6 | Apache-2.0 AND CNRI-Python | language service | |
| caniuse-lite | CC-BY-4.0 | web build data | Attribution licence for data |
| Commissioner (`@fontsource-variable/commissioner`) | OFL-1.1 | web UI font | Font may be bundled; not sold on its own |
| DejaVu Sans (`packages/core/ag_core/assets/fonts`) | Bitstream Vera / DejaVu free licence (LICENSE-DejaVu.txt) | PDF export | Licence text shipped next to the fonts |
| Datasets (HC3, MAGE, Greek sources) | CC-BY-SA-4.0, Apache-2.0, CC-BY-4.0, CC-BY-SA-3.0/GFDL | research only | docs/DATASET_CARD.md; no model trained on them is shipped as validated |
| This repository | none chosen | – | The owner must choose a licence before distribution |

## Runtime services (containers)

| Service | Image | Licence |
|---|---|---|
| Database | `pgvector/pgvector:pg16` | PostgreSQL License |
| Broker | `valkey/valkey:8-alpine` | BSD-3-Clause |
| Reverse proxy (institutional profile) | `caddy:2-alpine` | Apache-2.0 |
| OCR (optional, in the backend image) | Tesseract 5 + `ell`, `eng` data | Apache-2.0 |

No AGPL or GPL component is linked into the application. Everything is free to run; no paid service is
required by any profile.
