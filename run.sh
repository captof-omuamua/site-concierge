#!/usr/bin/env sh
# Index the demo site and serve everything on http://127.0.0.1:8000
set -e
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
exec uv run concierge demo "$@"
