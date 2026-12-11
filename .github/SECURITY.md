# Reporting a security problem

Please do not report security problems in public issues, pull requests or discussions.

Use **Security > Report a vulnerability** on this repository (GitHub's private vulnerability reporting). The
report reaches the maintainers only. If the button is missing, private reporting has not been enabled yet:
open an issue that asks for a private contact, without describing the problem.

Include the version (`academicguard --version`, or Settings > App on this device in the web app), what you did,
what happened and what you expected. Never include student documents, personal data or credentials; use
synthetic test files.

Security fixes go to the default branch and the next release; older versions are not maintained. The security
design is described in docs/SECURITY.md, and the audit of version 0.9.0 with its residual risks in
docs/SECURITY_AUDIT.md.
