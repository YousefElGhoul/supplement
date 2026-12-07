#!/usr/bin/env bash
# Undo Omarchy 4.6's Files migration (1794330979) and FileChooser migration (1794775358).
set -euo pipefail

if (( EUID == 0 )) || (( $# != 0 )); then
  echo "Run $0 as your desktop user, without arguments." >&2
  exit 1
fi

config=${XDG_CONFIG_HOME:-$HOME/.config}
data=${XDG_DATA_HOME:-$HOME/.local/share}
backup_dir=${XDG_STATE_HOME:-$HOME/.local/state}/omarchy/nautilus-rollback
launcher=$HOME/.local/bin/folio
nautilus_id=org.gnome.Nautilus

# Keep packaged launchers and integrations working through the normal user PATH.
shim=$(cat <<'EOF'
#!/usr/bin/env bash
# Managed by restore-nautilus.sh.
if (( $# == 1 )) && [[ -f $1 ]]; then
  exec nautilus --select -- "$1"
fi
exec nautilus --new-window -- "$@"
EOF
)
if [[ -e $launcher || -L $launcher ]]; then
  if [[ -L $launcher || ! -f $launcher || $(<"$launcher") != "$shim" ]]; then
    echo "Refusing to replace an existing launcher: $launcher" >&2
    exit 1
  fi
fi

update_config() {
  local target temporary backup
  target=$(realpath -e "$1")
  shift
  temporary=$(mktemp --tmpdir="$(dirname "$target")" .nautilus-rollback.XXXXXXXX)
  if ! "$@" "$target" >"$temporary"; then
    rm -f -- "$temporary"
    return 1
  fi
  if cmp -s -- "$temporary" "$target"; then
    rm -f -- "$temporary"
    return 0
  fi
  install -d -m 700 -- "$backup_dir"
  backup=$(mktemp "$backup_dir/$(basename "$target").XXXXXXXX")
  cp -p -- "$target" "$backup"
  chmod --reference="$target" -- "$temporary"
  mv -f -- "$temporary" "$target"
  echo "Updated $target (backup: $backup)"
}

run_pacman() {
  local reason=$1
  shift
  local cmd=(/usr/bin/pacman "$@")
  if [[ -t 0 ]]; then
    sudo "${cmd[@]}"
  else
    omarchy-shell -q omarchy.polkit expect "${cmd[*]}" "$reason"
    pkexec "${cmd[@]}"
  fi
}

restore_packages() {
  local package
  local missing=()
  # These are the file-manager packages this machine had before 4.6.
  # Sushi was already absent; Yaru was removed separately by 1794397144.
  for package in nautilus nautilus-python yaru-icon-theme; do
    if ! pacman -Qq "$package" &>/dev/null; then
      missing+=("$package")
    fi
  done
  if pacman -Qq folio &>/dev/null; then
    if (( ${#missing[@]} )); then
      run_pacman "Download Nautilus and its packages before removing Folio" \
        -Sw --needed --noconfirm -- "${missing[@]}"
    fi
    run_pacman "Remove Folio so Nautilus can own the file-manager service" -R --noconfirm -- folio
  fi
  if (( ${#missing[@]} )); then
    run_pacman "Restore Nautilus, its Python extensions, and the Yaru icon package" \
      -S --needed --noconfirm -- "${missing[@]}"
  fi
}

# Apply user settings even if installing the missing extras later needs a terminal.
if ! pacman -Qq nautilus &>/dev/null; then
  restore_packages
fi

install -d -- "$HOME/.local/bin"
if [[ ! -e $launcher ]]; then
  (set -o noclobber; printf '%s\n' "$shim" >"$launcher")
fi
chmod u+x -- "$launcher"

mime_lists=("$config/mimeapps.list" "$config/hyprland-mimeapps.list" "$data/applications/mimeapps.list")
existing_lists=()
for file in "${mime_lists[@]}"; do
  if [[ -f $file ]]; then
    existing_lists+=("$file")
    update_config "$file" perl -pe "s/([=;][\\h]*)folio\\.desktop(?=[\\h]*(?:;|$))/\${1}$nautilus_id.desktop/g"
  fi
done
if ! awk '
  /^\[/ { defaults = ($0 == "[Default Applications]") }
  defaults && /^inode\/directory[[:blank:]]*=/ { found = 1 }
  END { exit !found }
' /dev/null "${existing_lists[@]}"; then
  xdg-mime default "$nautilus_id.desktop" inode/directory
fi

shell_config=$config/omarchy/shell.json
if [[ -f $shell_config ]] && jq -e '.dock.pinned | arrays | index("folio") != null' "$shell_config" >/dev/null; then
  update_config "$shell_config" jq --arg id "$nautilus_id" \
    ".dock.pinned |= map(if . == \"folio\" then \$id else . end)"
fi

portal=$config/xdg-desktop-portal/hyprland-portals.conf
if [[ -f $portal ]] && grep -qx 'org\.freedesktop\.impl\.portal\.FileChooser=folio;gtk' "$portal"; then
  update_config "$portal" sed '/^org\.freedesktop\.impl\.portal\.FileChooser=folio;gtk$/d'
  if systemctl --user is-active --quiet xdg-desktop-portal.service; then
    systemctl --user restart xdg-desktop-portal.service
  fi
fi

restore_packages
printf 'Directory handler: %s\n' "$(xdg-mime query default inode/directory)"
