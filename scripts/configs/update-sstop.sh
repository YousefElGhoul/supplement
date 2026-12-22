#!/usr/bin/env bash
set -euo pipefail

command -v go >/dev/null || {
  echo "Go is required to update sstop." >&2
  exit 1
}

go install github.com/googlesky/sstop@latest
