#!/usr/bin/env bash
set -euo pipefail
bin=$HOME/.local/bin/github-mcp-server
[[ ! -x $bin ]] || exit 0
[[ $(uname -m) == x86_64 && ! -e $bin && ! -L $bin ]] || exit 1
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fsSL https://github.com/github/github-mcp-server/releases/download/v2.0.3/github-mcp-server_Linux_x86_64.tar.gz -o "$tmp/server"
echo "f797c20fe02a755865d0e2d46184ab47e31bf1619b0855b8d89c531e45a651c2  $tmp/server" | sha256sum -c -
tar -xzf "$tmp/server" -C "$tmp" --no-same-owner
install -Dm755 "$tmp/github-mcp-server" "$bin"
