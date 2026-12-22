#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
for suite in scripts/tests/*.py; do /usr/bin/python3 "$suite"; done
node --test scripts/tests/token-monitor-attribution.cjs dotfiles/herdr-app/.config/herdr-app/mods/usage-ghoul/quota.test.mjs
node scripts/tests/indicator-hover.cjs
node scripts/tests/patch-nightlight.cjs
shellcheck -S error scripts/*.sh scripts/configs/*.sh
git diff --check
gitleaks dir --redact --no-banner .
