#!/usr/bin/env bash
set -euo pipefail

expected_version="version: 10090 (7347430f4)"
expected_model_sha="91898433cf5ce0a8f45516a4cc3e9343b6e01d052d01f684309098c66a326c59"
model_path="${1:-}"

if [[ -z "$model_path" || ! -f "$model_path" ]]; then
  printf 'Usage: AI_AUDIOBOOK_LLAMA_API_KEY=<private-key> %s /absolute/path/to/Qwen3.5-9B-Q6_K.gguf\n' "$0" >&2
  exit 2
fi
if [[ -z "${AI_AUDIOBOOK_LLAMA_API_KEY:-}" ]]; then
  printf 'Set a private AI_AUDIOBOOK_LLAMA_API_KEY in this shell before starting llama.cpp.\n' >&2
  exit 2
fi

runtime="$(command -v llama-server)"
if [[ -z "$runtime" ]]; then
  printf 'llama-server is not installed or is absent from PATH.\n' >&2
  exit 2
fi
if ! "$runtime" --version 2>&1 | grep -Fq "$expected_version"; then
  printf 'llama-server does not match pinned %s.\n' "$expected_version" >&2
  exit 2
fi

actual_model_sha="$(shasum -a 256 "$model_path" | awk '{print $1}')"
if [[ "$actual_model_sha" != "$expected_model_sha" ]]; then
  printf 'Qwen model bytes do not match the pinned pilot SHA-256.\n' >&2
  exit 2
fi

exec "$runtime" \
  -m "$model_path" \
  --host 127.0.0.1 \
  --port 8080 \
  --cors-origins localhost \
  --no-webui \
  --api-key "$AI_AUDIOBOOK_LLAMA_API_KEY" \
  -c 8192 \
  -ngl 99
