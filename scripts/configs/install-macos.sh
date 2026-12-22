#!/usr/bin/env bash
# Optional x86-64 Reims installation, after Stow. Keep VM data outside Supplement.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
version=2026-12-14.9260837
bundle=reims-vgpu-$version-linux-x86_64
opt=$HOME/.local/opt
bin=$HOME/.local/bin
ctl=$bin/reims-ctl
[[ $(uname -m) == x86_64 && -x $bin/macos ]] || {
  echo 'Requires x86-64 Linux and the macos Stow package.' >&2
  exit 1
}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$opt"
if [[ ! -x $opt/$bundle/bin/reims-ctl ]]; then
  curl -fLSs "https://github.com/steelbrain/reims-vgpu/releases/download/$version/$bundle.tar.gz" -o "$tmp/archive"
  echo "d0ef3be8351bebc5f0cbc8c19289409cf3cb21d3288d8d588042bcc65a5d2e0c  $tmp/archive" | sha256sum -c -
  tar -xzf "$tmp/archive" --no-same-owner -C "$tmp"
  mv -T "$tmp/$bundle" "$opt/$bundle"
fi
if [[ ! -e $ctl ]]; then
  ln -s "$opt/$bundle/bin/reims-ctl" "$ctl"
fi
[[ $ctl -ef $opt/$bundle/bin/reims-ctl ]] || { echo "Check existing $ctl" >&2; exit 1; }

if [[ ! -x $opt/sshfs ]]; then
  [[ -x /usr/bin/sshfs ]] || { echo 'Install sshfs first.' >&2; exit 1; }
  ln -s /usr/bin/sshfs "$opt/sshfs"
fi
rev=1ffb2aff1003e06fcfe809a0a5de41a4abb285d5
bridge=$bin/reims-clipboard
if [[ ! -e $bridge ]]; then
  curl -fLSs "https://raw.githubusercontent.com/vintoware/reims-clipboard/$rev/reims-clipboard" -o "$tmp/bridge"
  echo "2a92f447b1a412ec24c5e938565aa73e66ab7bd8f9f89028af43f93bc59a7b52  $tmp/bridge" | sha256sum -c -
  patch "$tmp/bridge" < "$here/reims-clipboard.patch"
  install -m755 "$tmp/bridge" "$bridge"
fi
systemctl --user daemon-reload
if [[ ! -d $HOME/.local/share/reims-ctl/vms/tahoe-gpu ]]; then
  source_args=(--macos tahoe)
  if [[ $# == 1 ]]; then source_args=(--disk "$1" --disk-mode copy); fi
  "$ctl" create tahoe-gpu "${source_args[@]}" --cpus 4 --memory 6G \
    --resolution 1600x900 --graphics reims-vgpu --gpu auto --ssh-port 10022
fi
"$ctl" show tahoe-gpu
