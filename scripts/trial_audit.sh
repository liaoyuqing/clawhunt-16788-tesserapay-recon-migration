#!/usr/bin/env bash
# Host-side anti-cheat audit and external trial grading (needs docker CLI).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$HERE/trial_audit.py" "$@"
