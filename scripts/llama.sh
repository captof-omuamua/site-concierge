#!/usr/bin/env sh
# Start llama.cpp's server for the `local` backend. Needs LLAMA_SERVER_BIN and LLAMA_MODEL (see .env.example).
set -e
cd "$(dirname "$0")/.."
[ -f .env ] && . ./.env
exec "${LLAMA_SERVER_BIN:-llama-server}" -m "$LLAMA_MODEL" --port "${LLAMA_PORT:-8081}" -c 4096 -ngl "${LLAMA_GPU_LAYERS:-99}" --no-webui
