"""Provision an Omarchy login, keeping installation and updates separate."""

import argparse
import json
import os
import shlex
import shutil
import subprocess as sp
import tempfile
from pathlib import Path

from configs import inspect
from profiles import (
    HOME,
    PROFILES,
    SCRIPTS,
    desktops,
    lines,
    packages,
    plugins,
    resolve,
    select,
)

CONFIG = SCRIPTS / "configs"
BIN = HOME / ".local/bin"


def output(*cmd):
    return sp.check_output(cmd, text=True).strip()


def install_plugins(update=False):
    root = HOME / ".config/omarchy/plugins"
    root.mkdir(parents=True, exist_ok=True)
    for name, url, rev in plugins():
        dest = root / name
        if dest.is_symlink():
            raise SystemExit(f"Review plugin link: {dest}")
        if dest.exists():
            git = ["git", "-C", dest]
            if (
                not (dest / ".git").is_dir()
                or output(*git, "remote", "get-url", "origin") != url
            ):
                raise SystemExit(f"Check plugin origin: {dest}")
            if output(*git, "status", "--porcelain"):
                print("Keeping local changes:", dest)
                continue
            if update:
                sp.run(["omarchy-plugin-update", name], check=True)
            elif output(*git, "rev-parse", "HEAD") != rev:
                print("Keeping existing revision:", dest)
            sp.run(["omarchy-plugin-validate", dest], check=True)
            continue
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / name
            sp.run(["omarchy-git-url-check", url], check=True)
            sp.run(["git", "clone", "--no-checkout", "--", url, stage], check=True)
            sp.run(["git", "-C", stage, "checkout", "--detach", rev], check=True)
            sp.run(["omarchy-plugin-validate", stage], check=True)
            if json.loads((stage / "manifest.json").read_text())["id"] != name:
                raise SystemExit(f"Unexpected plugin ID: {name}")
            stage.rename(dest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="standard")
    for flag in ("dry-run", "no-pkg", "cleanup", "replace", "with-reims"):
        parser.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    groups = resolve(args.profile)
    if args.no_pkg and (args.cleanup or args.with_reims):
        parser.error("--no-pkg excludes cleanup and Reims installation")
    if args.cleanup and "standard" not in groups:
        parser.error("--cleanup requires standard or full")
    if args.with_reims and "virtualization" not in groups:
        parser.error("--with-reims requires virtualization or full")
    os.chdir(HOME)
    names = select(args.profile)
    print("Stow:", *names, flush=True)
    for _, _, path, state in inspect(names):
        if state in ("FOREIGN", "BROKEN", "MODIFIED", "CONFLICT"):
            print(state, path)
            if not (args.replace or args.dry_run):
                raise SystemExit(
                    "Review with diff.sh, then adopt or pass --replace for backed-up replacement"
                )

    def run(*cmd, **kwargs):
        if args.dry_run:
            print("[dry-run]", shlex.join(map(str, cmd)))
        else:
            sp.run(cmd, check=True, **kwargs)

    if not args.no_pkg:
        if not args.dry_run and not Path("/etc/arch-release").exists():
            parser.error("Package installation requires Arch Linux")
        installed = (
            set(output("pacman", "-Qq").splitlines())
            if shutil.which("pacman")
            else set()
        )
        for manager in ("pacman", "yay"):
            missing = sorted(set(packages(groups, manager)) - installed)
            if missing:
                run(
                    *(["sudo", "pacman"] if manager == "pacman" else ["yay"]),
                    "-S",
                    "--needed",
                    *missing,
                )
    sp.run(
        [
            SCRIPTS / "stow.sh",
            "--profile",
            args.profile,
            *(["--dry-run"] if args.dry_run else []),
        ],
        check=True,
    )
    run(CONFIG / "install-bash-hook.sh")
    if "laptop" in groups:
        if (HOME / ".config/hypr/hyprland.lua").exists():
            run(CONFIG / "install-hyprland-hook.sh")
        else:
            print("Skipping Hyprland hook: no Lua configuration")
    if args.no_pkg:
        return
    if "development" in groups:
        tools = [t for group in groups for t in PROFILES[group].get("tools", [])]
        run("mise", "install", *tools)
        for name, module in [
            ("lazycommit", "m7medvision/lazycommit@v1.5.4"),
            ("sstop", "googlesky/sstop@v0.1.2"),
        ]:
            if not (BIN / name).exists():
                run(
                    "mise",
                    "exec",
                    "go",
                    "--",
                    "go",
                    "install",
                    "github.com/" + module,
                    env=dict(os.environ, GOBIN=str(BIN)),
                )
        extensions = (
            []
            if args.dry_run
            else output("code", "--list-extensions").lower().splitlines()
        )
        for ext in lines(SCRIPTS / "packages/vscode-extensions.txt"):
            if ext.lower() not in extensions:
                run("code", "--install-extension", ext)
    if "ai" in groups:
        if not (HOME / ".hermes/venv/bin/hermes").exists() and not shutil.which(
            "hermes"
        ):
            run("omarchy-install-hermes-cli", "--now")
        run(CONFIG / "install-github-mcp.sh")
        run(
            CONFIG / "install-skills.sh",
            env=dict(os.environ, SUPPLEMENT_MISSING_ONLY="1"),
        )
        run(CONFIG / "install-token-monitor.sh")
        run(CONFIG / "install-playwright-mcp.sh")
        print(
            "Authentication: run scripts/configs/auth.sh for missing Git or agent credentials"
        )
        if (
            args.dry_run
            or sp.run(
                ["systemctl", "--user", "show-environment"], stdout=sp.DEVNULL
            ).returncode
            == 0
        ):
            run("systemctl", "--user", "daemon-reload")
            units = [
                "omarchy-agent-usage-opencode.timer",
                "omarchy-agent-usage-opencode.path",
            ]
            if any((HOME / ".config/linear-agents").glob("*.env")):
                units.append("linear-agent-token.timer")
            if (HOME / ".config/token-monitor/hub.secret").is_file():
                units.append("token-monitor.service")
            run("systemctl", "--user", "enable", "--now", *units)
    if "desktop" in groups:
        if args.dry_run:
            for row in plugins():
                print("[dry-run] plugin", *row)
        else:
            install_plugins()
        run("omarchy-default-terminal", "kitty")
        if "ai" in groups:
            run("omarchy-default-agent", "--select", "opencode")
        ids = desktops()
        for row in lines(SCRIPTS / "packages/defaults.txt"):
            mime, desktop = row.split()
            if args.dry_run or desktop in ids:
                run("xdg-mime", "default", desktop, mime)
    if args.with_reims:
        if args.dry_run or all(
            os.access(p, os.R_OK | os.W_OK) for p in ("/dev/kvm", "/dev/udmabuf")
        ):
            run(CONFIG / "install-macos.sh")
        else:
            print("Skipping Reims: check KVM and udmabuf access")
    if args.cleanup:
        unwanted = installed.intersection(lines(SCRIPTS / "packages/unwanted.txt"))
        if not args.dry_run:
            sp.run(
                [
                    "pacman",
                    "-Qq",
                    *packages(groups, "pacman"),
                    *packages(groups, "yay"),
                ],
                check=True,
                stdout=sp.DEVNULL,
            )
        if unwanted:
            run("sudo", "pacman", "-R", *sorted(unwanted))


if __name__ == "__main__":
    main()
