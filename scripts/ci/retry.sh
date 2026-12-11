#!/usr/bin/env bash
# Run a command that only downloads or installs something, and run it again after a pause if it fails, so that a
# package mirror that is briefly unavailable does not fail the whole CI run. Never use it for a test: a test
# that fails must fail the run.
#   scripts/ci/retry.sh ATTEMPTS DELAY_SECONDS command [args...]
set -uo pipefail
attempts="$1"; delay="$2"; shift 2
status=1
for ((i = 1; i <= attempts; i++)); do
  "$@" && exit 0
  status=$?
  if [ "$i" -lt "$attempts" ]; then
    echo "retry.sh: attempt $i of $attempts failed (exit $status); trying again in ${delay}s" >&2
    sleep "$delay"
  fi
done
echo "retry.sh: all $attempts attempts failed (last exit $status)" >&2
exit "$status"
