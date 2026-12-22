# OpenCode

Run `opencode` from a project directory. Mise manages the V2 CLI (requires Mise
2026.10.9 or newer), and OpenCode starts or discovers its own background service.
Herdr and the Tmuxp AI layouts use the same CLI. The desktop AUR package remains
in [`scripts/packages/yay.txt`](../scripts/packages/yay.txt).

Check the shared service with `opencode service status` and
`opencode api get /api/info`. To connect the [official mobile app](https://opencode.ai/mobile),
run `opencode pair --remote` and scan the one-time QR code in the app. OpenCode
asks for approval before it first enables remote access through OpenTunnel.

## Playwright MCP

OpenCode and Claude Code use the same `playwright-mcp-sandbox` launcher.
Enable `playwright` (Chromium) and `playwright-webkit` in OpenCode's `/mcps`.
Claude Code registers both at user scope; manage them per project with `/mcp`.
Use `localhost` for development servers. Bubblewrap shares the network but
keeps your home and project files out of the browser sandbox.

The AI profile installs `bubblewrap` and runs
`scripts/configs/install-playwright-mcp.sh`. Older WebKit builds may require
`libxml2-legacy` and `icu74`; the launcher also supports a private compatibility
tree under `~/.local/share/playwright-mcp/compat/usr/lib`. Run that script
again after switching Claude accounts. The launcher uses Mise's `@playwright/mcp`
to install matching browsers in `~/.cache/playwright-mcp/browsers`. To prefetch
after an update, run `playwright-mcp-sandbox --prepare`. Check `install.log`
next to the browser cache for installation errors. Each server runs in a
systemd user service limited to 768 MiB with swap disabled.

## Plugins

Supplement's OpenCode dotfiles include Jevvy Permissions and
`opencode-mobile-notifications`. Deploy them with `./scripts/stow.sh`, then run
`opencode plugin list` to check that both are loaded. The mobile notifications
plugin sends encrypted alerts to the paired iOS app when a session finishes or
needs input.

### Jevvy Permissions

Jevvy reviews shell commands that reach Supplement's default shell `ask` rule.
It can approve harmless commands; uncertain requests still prompt. Explicit
allows, denies, and non-shell permissions continue through OpenCode as usual.
Jevvy sends the full command to OpenCode Zen for review, so avoid putting
secrets in shell command arguments.

Supplement uses `jev-1.13-free`, the limited-time free Zen model. Create an
[OpenCode Console API key](https://opencode.ai/docs/en/zen/#jev) and run this
from the Supplement checkout:

```bash
python3 scripts/configs/jevvy-key.py
```

Paste the key at the hidden prompt. Jevvy needs an API key even if OpenCode is
already signed in through OAuth. The script saves the key to the gitignored
`~/.config/opencode/jevvy.env`, sets `OPENCODE_API_KEY` in
OpenCode's private service settings, restarts the service, and checks Jevvy's
status. Both files are written with owner-only permissions. To reapply a saved
key, run the script again and press Enter at the prompt.

## Upgrading an existing Supplement installation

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
   If you changed service settings, run `opencode service restart` to apply them.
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
