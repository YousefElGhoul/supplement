#!/usr/bin/env bash
# Install the headless agent without modifying the active checkout or its state.
set -euo pipefail

repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
upstream=https://github.com/Javis603/token-monitor.git
revision=084e143a7acd00d088b8ba7ee6c7b115fef8ec5d
install_dir=${XDG_DATA_HOME:-$HOME/.local/share}/supplement/token-monitor
dry_run=false
action=install
usage() { echo "Usage: $0 [--dry-run] [--check-update | --update | --rollback]" >&2; exit 2; }
while (($#)); do
  case "$1" in
  --dry-run) dry_run=true ;;
  --check-update|--update|--rollback)
    [[ $action == install ]] || usage
    action=${1#--}
    ;;
  *) usage ;;
  esac
  shift
done

if $dry_run; then
  echo "[dry-run] Stow token-monitor and install its headless agent in $install_dir using mise"
  echo "[dry-run] Action: $action"
  exit 0
fi

install_dir=$(realpath -m -- "$install_dir")
case "$install_dir/" in
  "$repo_dir/"*) echo "Token Monitor must be installed outside $repo_dir" >&2; exit 1 ;;
esac
current=$install_dir/current
previous=$install_dir/previous
installed=
release_valid() {
  local resolved
  resolved=$(realpath -m -- "$1")
  [[ -L $1 && ${resolved%/*} == "$install_dir" && ${resolved##*/} == release.* &&
    -d $1/.git && -f $1/src/agent/agent.js ]]
}

if [[ $action != check-update ]]; then
  umask 077
  mkdir -p -- "$install_dir"
  exec 9<"$install_dir"
  flock -x 9
fi

if [[ -e $current || -L $current ]]; then
  if ! release_valid "$current"; then
    echo "Refusing to replace an unrecognized installation: $current" >&2
    exit 1
  fi
  installed=$(git -C "$current" rev-parse HEAD)
fi
if [[ $action == update || $action == check-update ]]; then
  remote=$(git ls-remote --exit-code "$upstream" refs/heads/main)
  revision=${remote%%$'\t'*}
  [[ $revision =~ ^[0-9a-f]{40}$ ]] || { echo 'Invalid upstream revision' >&2; exit 1; }
else
  revision=${installed:-$revision}
fi
if [[ $action == check-update ]]; then
  printf 'Installed: %s\nUpstream:  %s\n' "${installed:-none}" "$revision"
  exit 0
fi

replace_link() {
  local target=$1 link=$2 staging
  staging=$(mktemp -d "$install_dir/link.XXXXXXXX")
  ln -s -- "$target" "$staging/next"
  mv -Tf -- "$staging/next" "$link"
  rmdir -- "$staging"
}

activate() {
  local next=$1 old=
  if [[ -L $current ]]; then old=$(readlink -- "$current"); fi
  replace_link "$next" "$current"
  if [[ -n $old ]] && systemctl --user show-environment >/dev/null 2>&1 &&
      ! systemctl --user try-restart token-monitor.service; then
    replace_link "$old" "$current"
    systemctl --user try-restart token-monitor.service || :
    echo 'Service restart failed; restored the prior release' >&2
    return 1
  fi
  if [[ -n $old ]]; then replace_link "$old" "$previous"; fi
}

if [[ $action == rollback ]]; then
  if [[ -z $installed ]] || ! release_valid "$previous" || [[ $previous -ef $current ]]; then
    echo 'No previous Token Monitor release to restore' >&2
    exit 1
  fi
  activate "$(readlink -- "$previous")"
  echo "Token Monitor restored: $(git -C "$current" rev-parse HEAD)"
  exit 0
fi

patches=("$repo_dir/scripts/configs/token-monitor-refresh.patch" "$repo_dir/scripts/configs/token-monitor-quota.patch")
patch_digest=$(for patch in "${patches[@]}"; do sha256sum < "$patch"; done | sha256sum)

stow -d "$repo_dir/dotfiles" -t "$HOME" --no-folding token-monitor
bash "$repo_dir/scripts/configs/install-token-monitor-omarchy.sh"

if systemctl --user show-environment >/dev/null 2>&1; then
  systemctl --user daemon-reload
else
  echo 'No systemd user manager; run systemctl --user daemon-reload from your login session.'
fi

if [[ $installed != "$revision" || ! -f $current/.supplement-patches ||
      $(<"$current/.supplement-patches") != "$patch_digest" ]]; then
  candidate=$(mktemp -d "$install_dir/release.XXXXXXXX")
  trap 'if [[ ! $current -ef $candidate ]]; then rm -rf -- "$candidate"; fi' EXIT
  source=$upstream
  if [[ $installed == "$revision" ]]; then source=file://$(realpath -- "$current"); fi
  git clone --quiet --depth 1 --revision "$revision" "$source" "$candidate"
  (
    cd -- "$candidate"
    mise x node npm -- npm ci --omit=dev --include=optional --no-audit --no-fund --engine-strict
    mise x node -- node scripts/ensure-vendored-tokscale.js
    git apply "${patches[0]}"
    git apply "${patches[1]}"
    mise x node -- node --check src/agent/agent.js
    printf '%s\n' "$patch_digest" > .supplement-patches
  )
  activate "${candidate##*/}"
fi
echo "Token Monitor headless agent ready: $current"
