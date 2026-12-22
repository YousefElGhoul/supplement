#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$HOME"
case ${1:-all} in
  all) for group in --tools --plugins --skills; do "$here/update.sh" "$group"; done ;;
  --tools)
    mise upgrade
    export GOBIN="$HOME/.local/bin"
    for tool in lazycommit sstop; do mise exec go -- bash "$here/configs/update-$tool.sh"; done ;;
  --plugins) python3 -B -c 'import sys; sys.path.insert(0,sys.argv[1]); from setup import install_plugins; install_plugins(True)' "$here/lib" ;;
  --skills) "$here/configs/install-skills.sh" ;;
  *) echo 'Choose --tools, --plugins or --skills' >&2; exit 2 ;;
esac
