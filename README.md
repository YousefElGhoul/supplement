# Supplement

My Omarchy workstation, managed with GNU Stow. Start from an updated
Omarchy laptop with Python 3.11+, Git and yay. Clone into `~/supplement`.
Review the [installation and recovery checklist](docs/workstation.md) first.

```bash
./scripts/setup.sh --dry-run
./scripts/setup.sh                    # standard; stops on conflicting preferences
./scripts/configs/auth.sh             # optional private settings
./scripts/doctor.sh
```

For a smaller installation, choose a [profile](scripts/profiles.toml).
`--no-pkg` links files and installs shell hooks only; it requires GNU Stow.

```bash
./scripts/setup.sh --profile core,development --no-pkg
./scripts/diff.sh --package kitty
./scripts/adopt.sh --package kitty    # live file wins, after confirmation
./scripts/stow.sh --package kitty     # repository wins, with backup
```

Maintenance:

```bash
./scripts/doctor.sh --only stow
./scripts/update.sh --skills          # or --tools / --plugins
./scripts/test.sh
```

## OpenCode

See the [OpenCode setup and upgrade guide](docs/opencode.md).

## Token Monitor

See the [headless agent setup and service guide](dotfiles/token-monitor/.local/share/doc/token-monitor/README.md).

## macOS Tahoe

See [Reims setup, migration and sharing](docs/macos.md). The virtualization
profile links the launcher; the VM download and installation are opt-in.
