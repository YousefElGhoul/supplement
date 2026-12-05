# Supplement

Install everything:

```bash
./scripts/setup.sh [--dry-run] [--no-pkg]
```

Deploy only the dotfiles:

```bash
./scripts/stow.sh [--dry-run]
```

Install or update agent skills:

```bash
./scripts/configs/install-skills.sh
```

## OpenCode

Run `opencode` from a project directory. Mise manages the V2 CLI (requires Mise
2026.10.9 or newer), and OpenCode starts or discovers its own background service.
Herdr and the Tmuxp AI layouts use the same CLI. The desktop AUR package remains
in `scripts/packages/yay.txt`.

Check the shared service with `opencode service status` and
`opencode api get /api/info`. To connect the [official mobile app](https://opencode.ai/mobile),
run `opencode pair --remote` and scan the one-time QR code in the app. OpenCode
asks for approval before it first enables remote access through OpenTunnel.

### Upgrading an existing Supplement installation

In a Bash shell that loaded the old wrapper, run `unset -f opencode` before
running the migration commands below.

1. Back up the OpenCode data, config and state directories (see `opencode debug paths`),
   including the legacy `server.env` and any credential files it links to. Keep the
   backup private. Use SQLite's online backup for a live database, or close clients
   and stop both servers before copying it. Check `opencode debug paths db` and
   any legacy database override so the backup covers the database actually in use.
2. Review `server.env` privately. If it contains provider, MCP, or other variables
   the new service still needs, set them with `opencode service set env NAME VALUE`.
   Read secret values without printing them or entering them literally in shell history.
   The old `OPENCODE_PASSWORD` was for the foreground listener; the native service
   manages its own password. Keep its existing password to preserve mobile pairings.
   If you changed service settings, run `opencode service start` to apply them.
3. Verify the native service, existing sessions (`opencode session list` in a
   project), and MCP status (`opencode mcp list`). Then run
   `systemctl --user disable --now opencode.service` while the old unit is still
   present. Before updating the checkout, remove the legacy Stow link with
   `stow --delete -d dotfiles -t "$HOME" --no-folding systemd`. If you've already
   updated, remove the old `~/.config/systemd/user/opencode.service` symlink only
   if it points into Supplement's removed `dotfiles/systemd` package. Check that
   any enablement symlinks for that unit are gone and run `systemctl --user daemon-reload`.
4. Archive `server.env` outside the checkout once its required settings are
   verified. If it was symlinked, archive the file itself and remove the old link.
   Open fresh terminals for any launchers still using the old Bash wrapper.

## Token Monitor

See the [headless agent setup and service guide](dotfiles/token-monitor/.local/share/doc/token-monitor/README.md).

## Tests

```bash
python3 scripts/tests/stow.py
python3 scripts/tests/token-monitor.py
node scripts/tests/indicator-hover.cjs
node scripts/tests/patch-nightlight.cjs
```
