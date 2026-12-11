#!/usr/bin/env bash
# Run one CI step. If it fails, also report the last 60 lines of its output as a GitHub error annotation,
# so the reason is visible on the commit / pull request (and through the checks API) without the full log.
#   scripts/ci/step.sh "Title" command [args...]
set -uo pipefail
title="$1"; shift
log="$(mktemp)"
"$@" 2>&1 | tee "$log"
status=${PIPESTATUS[0]}
if [ "$status" -ne 0 ] && [ -n "${GITHUB_ACTIONS:-}" ]; then
  # strip colour codes and encode the text as a single workflow-command message
  msg="$(tail -n 60 "$log" | sed -E 's/\x1b\[[0-9;]*[A-Za-z]//g' \
    | python3 -c 'import sys; print(sys.stdin.read().replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"), end="")')"
  echo "::error title=${title} (exit ${status})::${msg}"
fi
rm -f "$log"
exit "$status"
