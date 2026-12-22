# Installing and maintaining Supplement

## Another laptop

1. Finish Omarchy onboarding and a full system update. Reboot if needed.
   Sign into the graphical session as your normal user. Make a separate
   backup of personal files and secrets. Check `git`, `python3` (3.11+),
   `yay`, `~/.bashrc` and the user systemd manager. Keep the checkout at
   `~/supplement` for the shell shortcuts.
2. Choose a profile and review `./scripts/setup.sh --dry-run --profile standard`.
   This queries installed packages without refreshing package databases.
   Review AUR builds. If package downloads are stale, perform another full
   Omarchy update. Never refresh the package database alone.
3. Close applications that save preferences, especially Herdr. Review
   `./scripts/diff.sh --profile standard`. For an existing Git configuration,
   first preserve identity, signing and credential sections in
   `~/.config/git/config.local` (mode 600). The tracked file includes it.
   Also check `~/.gitconfig`, which Git reads separately.
4. Run `./scripts/setup.sh`. If conflicts remain, decide which copy wins
   using the recovery steps below. `--replace` authorizes backed-up
   replacement across the selected profiles. Setup can prompt for sudo;
   it uses `pacman -S --needed` and yay. It leaves the OS upgrade to you.
   Only `--cleanup` with standard or full offers to remove packages in
   `scripts/packages/unwanted.txt`, after verifying requested packages.
5. Authenticate, then log out and back in for the new PATH and shell plugins.
   Run `./scripts/doctor.sh --profile standard` and `./scripts/test.sh`.
   Open the desktop apps and check the bar, shortcuts and default handlers.
   Save a preference and rerun `./scripts/diff.sh` to catch apps that replace links.

## Selection

`scripts/profiles.toml` lists dependencies and the Stow packages and Mise
tools each profile selects. Combine names with commas. Selection is additive:
switching to a smaller profile leaves other installed components alone.

| Profile | Adds | Requires |
| --- | --- | --- |
| core | Bash, Kitty, Git and utilities | — |
| development | Mise, Rust/Tauri, Android tools, Docker, Herdr, editors | core |
| ai | Agents, skills, MCP, usage and authentication helpers | development |
| desktop | Applications, Omarchy plugins, dock, MIME defaults | core |
| laptop | Hyprland integration and device tools | desktop, ai |
| standard | Usual workstation | laptop |
| extras | Games, creative tools, alternate browsers and local inference | desktop |
| virtualization | Reims launchers, service definitions and prerequisites | core |
| full | All profiles | standard, extras, virtualization |

The shared desktop layout references Herdr and the generated Token Monitor
widget. A desktop-only deployment can report these missing until development
and ai are installed. The shared Mise file declares all tools, but setup
installs only the selected tool lists. The development profile uses Mise's
GitHub CLI. Go utilities go into `~/.local/bin`; check `type -a lazycommit
sstop` for older copies earlier in PATH. Use Craft Launcher for Filmcraft.

`./scripts/setup.sh --profile virtualization --with-reims` explicitly opts
into the VM download. See [macOS migration](macos.md) before creating a disk.
Even `full` alone skips VM creation. For configuration only, add `--no-pkg`;
it skips installers, updates, service activation, MIME changes and sudo.
`./scripts/stow.sh` alone deploys **every** package, including VM launchers.

## Private setup and services

Run `./scripts/configs/auth.sh` in a terminal. Blank input skips each
integration. It preserves existing files. Keep secrets outside the checkout
and backup folders private. Never put API keys on command lines.

- Run `gh auth login` and confirm with `gh auth status`. The GitHub MCP
  wrapper uses this session. OpenCode's remote GitHub integration reads a
  separate limited token from `~/.config/opencode/github-pat.env`.
- Use distinct Linear OAuth app credentials for `claude-code` and `opencode`.
  The helper creates `~/.config/linear-agents/<app>.env` and renews the
  corresponding `.token`. The daily timer refreshes old tokens. After
  credential rotation, securely move the old cached token aside and run
  `~/.local/bin/linear-agent-token --refresh-all`. Avoid printing tokens.
- Follow [OpenCode](opencode.md) for service sign-in, Jevvy and browser
  setup. Sign in to the other agents separately. Check Chromium and WebKit
  on the target machine; browser libraries can vary with the MCP version.
- Follow the [Token Monitor guide](../dotfiles/token-monitor/.local/share/doc/token-monitor/README.md)
  for its separate hub credential and activation. Its generated panel uses
  private Token Monitor state. The OpenCode usage timer and path watcher
  merge usage into the stock Omarchy Codex record, preserving the base record.
- Check `./scripts/doctor.sh --only services` and `--only credentials`.
  Missing optional credentials can leave their services inactive. Use
  `systemctl --user daemon-reload` after changing units. Check the affected
  unit with `systemctl --user status UNIT`. Keep logs private.

## Hardware and desktop

The keyboard control checks Hyprland for `at-translated-set-2-keyboard`.
If needed, put a single `keyboard=DEVICE_NAME` line in the local file
`~/.config/supplement/hardware.conf`, using the name from `hyprctl devices`.
Check status before toggling. Webcam locking requires a supported USB device
and explicit authorization. Verify displays, scaling, GPU, drivers, SSH keys,
Docker permissions, Tailscale login and any Android SDKs locally. Do not copy
boot, disk, driver or network identity settings between machines.

`scripts/packages/defaults.txt` maps installed handlers only. Check Nautilus
and the file chooser after Omarchy updates. The optional scripts under
`overrides/omarchy/` are manual: inspect them before use. This Omarchy build
hardcodes the nightlight temperature; setup never patches `/usr/share/omarchy`.
Omarchy still owns generated themes and stock hooks.

## Drift and recovery

- `./scripts/diff.sh --package kitty` prints paths and states only.
  `LINKED` points into the repo; `IDENTICAL` is a separate copy.
  Review `MODIFIED` privately. A setting saved through an intact link
  changes the checkout directly, so review `git diff` and untracked files too.
- To keep live settings, preview `./scripts/adopt.sh --package kitty --dry-run`
  and repeat without `--dry-run`. Adoption scans modified files, saves prior
  repository files in `adopt-*/PACKAGE/`, and atomically replaces each live
  copy with a relative link. Review sensitive files yourself before adopting:
  automated scans cannot recognize every secret. Resolve missing files,
  directories, broken links and foreign links manually first.
- To keep repository settings, preview `./scripts/stow.sh --package kitty --dry-run`,
  then repeat without `--dry-run`. Stow saves conflicts with their original
  home-relative paths under `stow-*/`. Herdr uses a single directory link
  and a separate `stow-herdr-*/` backup. Its generated state stays ignored.
- Backups live in `${XDG_STATE_HOME:-$HOME/.local/state}/supplement/backups`.
  Use the exact directory printed during the run. Operations can stop midway.
  To undo a Stow replacement, close the app, verify the destination is the
  expected link, unlink that link, then copy the saved original back with
  `cp -a`. To undo adoption, restore the saved file under `dotfiles/PACKAGE/`
  after preserving newer edits. Rerun `diff.sh` before redeploying.
  Packages, accounts and VM disks have separate lifecycles.

## Maintenance

`supp` enters the checkout. `supplement doctor`, `supplement diff kitty`,
`supplement adopt kitty` and `supplement test` call the corresponding scripts.
Doctor is read-only; `--json` distinguishes required failures from warnings.
Use `--only stow`, `packages`, `services`, `credentials`, `desktop`,
`hardware` or `virtualization`. Select the installed profile explicitly on
smaller machines. Review duplicate binaries before removing older versions.

Use `./scripts/update.sh --tools`, `--skills` or `--plugins`; without a
flag it runs all three. Mise's configured automatic updates still apply.
Plugin installs use the tested commits in `scripts/packages/omarchy-plugins.txt`.
Updates skip dirty checkouts; review and record new tested revisions in the
manifest. To recover, move the affected plugin directory outside the plugin
tree and rerun desktop setup. The test runner uses system Python with
PyYAML, Node, ShellCheck, Lua, desktop-file-utils, systemd, Stow and Gitleaks.
Run it from the installed workstation; unit verification checks local helpers.
