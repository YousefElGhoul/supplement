#!/usr/bin/env bash
# Interactive, optional first-run configuration. Never replace credentials.
set +x
set -euo pipefail
umask 077
set -C
here=$(cd "$(dirname "$0")" && pwd -P)
cd "$HOME"
[[ -t 0 ]] || { echo 'Run from a terminal.' >&2; exit 1; }
for dir in git opencode linear-agents token-monitor; do
  case "$(realpath -m ".config/$dir")/" in
    "${here%/scripts/configs}/"*) echo 'Refusing to store credentials in checkout' >&2; exit 1 ;;
  esac
done
if [[ ! -e .config/git/config.local && ! -L .config/git/config.local ]]; then
  read -rp 'Git name (blank skips): ' name
  if [[ -n $name ]]; then
    read -rp 'Git email: ' email
    mkdir -p .config/git
    git config --file .config/git/config.local user.name "$name"
    git config --file .config/git/config.local user.email "$email"
  fi
fi
[[ -x .local/bin/linear-agent-token ]] || exit 0
for app in opencode claude-code; do
  file=".config/linear-agents/$app.env"
  [[ ! -e $file && ! -L $file ]] || continue
  read -rsp "Linear $app client ID (blank skips): " id
  echo
  [[ -n $id ]] || continue
  read -rsp 'Client secret: ' secret
  echo
  [[ -n $secret ]] || continue
  mkdir -p .config/linear-agents
  printf 'LINEAR_CLIENT_ID=%q\nLINEAR_CLIENT_SECRET=%q\n' "$id" "$secret" > "$file"
  unset secret
done
if compgen -G '.config/linear-agents/*.env' >/dev/null; then
  .local/bin/linear-agent-token --refresh-all
  systemctl --user enable --now linear-agent-token.timer
fi
if [[ ! -e .config/opencode/github-pat.env ]]; then
  read -rsp 'GitHub MCP token (blank skips): ' pat
  echo
  if [[ -n $pat ]]; then
    mkdir -p .config/opencode
    printf %s "$pat" > .config/opencode/github-pat.env
  fi
fi
echo "Optional: gh auth login; $here/jevvy-key.py; $here/set-token-monitor-secret.sh"
