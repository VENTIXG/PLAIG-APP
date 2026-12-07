# End-to-end tests

Not automated in Phase 1. A browser smoke test (login, upload of a Greek/English PDF, processing,
text preview, engine statuses, paste, delete, sign-out) was run manually with Playwright against
both the local servers and the Docker Compose stack; see docs/PHASE_1_HANDOFF.md. Automating it
here (Playwright test runner, seeded test database) is a Phase 4 task.
