#!/usr/bin/env bash
set -euo pipefail
bash /app/environment/scripts/bootstrap.sh
exec "$@"
