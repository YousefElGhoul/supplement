#!/usr/bin/env bash
set -euo pipefail

launcher=$HOME/.local/bin/playwright-mcp-sandbox
"$launcher" --prepare

# Claude stores user MCPs alongside private state. Let its CLI own that file.
cd "$HOME"
if ! command -v claude >/dev/null; then
  mise install claude
  PATH="$(mise where claude):$PATH"
fi
for engine in chromium webkit; do
  name=playwright
  if [[ $engine == webkit ]]; then name=playwright-webkit; fi
  if ! claude mcp get "$name" >/dev/null 2>&1; then
    claude mcp add --scope user "$name" -- "$launcher" "$engine"
  fi
done
