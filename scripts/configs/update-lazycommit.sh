#!/usr/bin/env bash
set -euo pipefail

command -v go >/dev/null || {
  echo "Go is required to update lazycommit." >&2
  exit 1
}

go install github.com/m7medvision/lazycommit@latest
