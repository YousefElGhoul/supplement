"""Read-only doctor and drift reports, plus explicit adoption."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import re
from pathlib import Path

from configs import adopt, inspect
from profiles import (
    HOME,
    PROFILES,
    desktops,
    packages,
    plugins,
    resolve,
    select,
)


def query(*args):
    if not shutil.which(args[0]):
        return ""
    return subprocess.run(
        args, capture_output=True, text=True, timeout=12
    ).stdout.strip()


def doctor(args, names, rows):
    report = []
    groups = resolve(
        args.profile
        or (
            "standard,virtualization"
            if (HOME / ".local/bin/reims-ctl").exists()
            else "standard"
        )
    )

    def check(group, label, ok, detail="missing", optional=False):
        report.append(
            {
                "group": group,
                "name": str(label),
                "status": "OK" if ok else detail,
                "required": not optional,
            }
        )

    if args.only in (None, "stow"):
        for _, _, dest, state in rows:
            check("stow", dest.relative_to(HOME), state == "LINKED", state)
        for pkg, path, marker in [
            ("bash", ".bashrc", "bash/supplement.sh"),
            ("hyprland", ".config/hypr/hyprland.lua", "hyprland_overrides"),
        ]:
            if pkg in names and not args.package:
                p = HOME / path
                check("stow", path + " hook", p.is_file() and marker in p.read_text())
    if args.only in (None, "packages"):
        installed = set(query("pacman", "-Qq").splitlines())
        for manager in ("pacman", "yay"):
            for package in packages(groups, manager):
                check(
                    "packages",
                    package,
                    package in installed
                    or (
                        package == "sshfs"
                        and os.access(HOME / ".local/opt/sshfs", os.X_OK)
                    ),
                )
        for group in groups:
            for tool in PROFILES[group].get("tools", []):
                check(
                    "packages",
                    "mise:" + tool,
                    (
                        HOME
                        / ".local/share/mise/installs"
                        / tool.replace(":", "-")
                        .replace("@", "")
                        .replace("/", "-")
                        .replace("_", "-")
                    ).is_dir()
                    or shutil.which(tool),
                    optional=True,
                )
        if "development" in groups:
            shell = HOME / ".config/bash/supplement.sh"
            text = shell.read_text() if shell.is_file() else ""
            for alias in ("hdev", "hddev", "thdev", "thddev"):
                match = re.search(rf"^alias {alias}='([^ ']+)", text, re.M)
                check(
                    "packages",
                    alias,
                    match and os.access(HOME / ".local/bin" / match[1], os.X_OK),
                )
            for name in ("gh", "gcloud", "lazycommit", "sstop", "herdr-app"):
                copies = {
                    str(p.resolve())
                    for root in os.get_exec_path()
                    if (p := Path(root) / name).is_file() and "shims" not in p.parts
                }
                if len(copies) > 1:
                    check(
                        "packages",
                        name,
                        False,
                        "multiple binaries; using " + str(shutil.which(name)),
                        optional=True,
                    )
            for cmd in (
                "herdr",
                "herdr-app",
                "jq",
                "tmuxp",
                "lazycommit",
                "sstop",
                "docker",
                "rustc",
                "cargo",
            ):
                check("packages", cmd + " on PATH", shutil.which(cmd))
    if args.only in (None, "services"):
        units = []
        if "ai" in groups:
            units += [
                "linear-agent-token.timer",
                "omarchy-agent-usage-opencode.timer",
                "omarchy-agent-usage-opencode.path",
                "token-monitor.service",
            ]
        if "virtualization" in groups:
            units += ["tahoe-files.service", "reims-clipboard.service"]
        for unit in units:
            enabled = query("systemctl", "--user", "is-enabled", unit)
            active = query("systemctl", "--user", "is-active", unit)
            check(
                "services",
                unit,
                enabled == "enabled" and active in ("active", "activating"),
                f"{enabled or 'unknown'} / {active or 'unknown'}",
            )
    if args.only in (None, "credentials") and "ai" in groups:
        for path in [
            "linear-agents/opencode.env",
            "linear-agents/claude-code.env",
            "linear-agents/opencode.token",
            "linear-agents/claude-code.token",
            "opencode/github-pat.env",
            "opencode/jevvy.env",
            "token-monitor/hub.secret",
        ]:
            p = HOME / ".config" / path
            check(
                "credentials",
                path,
                not p.is_symlink()
                and p.is_file()
                and p.stat().st_size
                and not p.stat().st_mode & 0o077,
                "missing, empty or too permissive",
                optional=True,
            )
    if args.only in (None, "desktop") and "desktop" in groups:
        ids = desktops()
        d = HOME / ".config/omarchy"
        for plugin, _, rev in plugins():
            path = d / "plugins" / plugin
            check("desktop", plugin, (path / "manifest.json").is_file())
            check(
                "desktop",
                plugin + " revision",
                query("git", "-C", str(path), "rev-parse", "HEAD") == rev,
                "differs from tested revision",
                optional=True,
            )
        shell = d / "shell.json"
        if shell.is_file():
            try:
                layout = json.loads(shell.read_text())
            except ValueError:
                check("desktop", "shell.json", False, "invalid JSON")
                layout = {}
            for section in layout.get("bar", {}).get("layout", {}).values():
                for item in section:
                    widget = item.get("id", "")
                    if widget and not widget.startswith("omarchy."):
                        check(
                            "desktop",
                            widget,
                            (d / "plugins" / widget / "manifest.json").is_file(),
                        )
            for pin in layout.get("dock", {}).get("pinned", []):
                check("desktop", pin, pin + ".desktop" in ids, "missing dock entry")
        for f in (HOME / ".config").glob("*mimeapps.list"):
            for line in f.read_text().splitlines():
                if "=" in line and not line.startswith("#"):
                    for key in line.split("=", 1)[1].split(";"):
                        if key and key not in ids:
                            check("desktop", key, False, "missing MIME handler")
    if args.only in (None, "hardware") and "laptop" in groups:
        check(
            "hardware",
            "internal display",
            any(Path("/sys/class/drm").glob("card*-eDP-*")),
            optional=True,
        )
        check("hardware", "webcam", any(Path("/dev").glob("video*")), optional=True)
    if args.only in (None, "virtualization") and "virtualization" in groups:
        for device in ["/dev/kvm", "/dev/udmabuf"]:
            check("virtualization", device, os.access(device, os.R_OK | os.W_OK))
        check(
            "virtualization", "Reims", os.access(HOME / ".local/bin/reims-ctl", os.X_OK)
        )
        check(
            "virtualization",
            "Tahoe disk",
            (HOME / ".local/share/reims-ctl/vms/tahoe-gpu/disk.qcow2").is_file(),
        )
        check(
            "virtualization",
            "Vulkan ICD",
            any(Path("/usr/share/vulkan/icd.d").glob("*.json")),
        )
    if args.json:
        print(json.dumps(report))
    else:
        for item in report:
            if item["status"] != "OK":
                print(f"{item['group']}: {item['name']}: {item['status']}")
        print(f"{sum(i['status'] == 'OK' for i in report)}/{len(report)} checks passed")
    return int(any(i["required"] and i["status"] != "OK" for i in report))


def main():
    action = sys.argv[1]
    parser = argparse.ArgumentParser(prog=action)
    parser.add_argument("--package", required=action == "adopt")
    if action != "adopt":
        parser.add_argument("--profile")
    if action == "doctor":
        parser.add_argument("--json", action="store_true")
        parser.add_argument(
            "--only",
            choices=[
                "stow",
                "packages",
                "desktop",
                "services",
                "hardware",
                "credentials",
                "virtualization",
            ],
        )
    if action == "adopt":
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--yes", action="store_true")
    args = parser.parse_args(sys.argv[2:])
    if args.package == "":
        parser.error("Specify a nonempty package name")
    if (
        action == "doctor"
        and not args.profile
        and not args.package
        and not os.getenv("SUPPLEMENT_REPO")
    ):
        args.profile = (
            "standard,virtualization"
            if (HOME / ".local/bin/reims-ctl").exists()
            else "standard"
        )
    names = select(getattr(args, "profile", None), args.package)
    rows = list(inspect(names)) if getattr(args, "only", None) in (None, "stow") else []
    if action == "doctor":
        return doctor(args, names, rows)
    for pkg, _, dest, state in rows:
        print(f"{state:10} {pkg}: {dest.relative_to(HOME)}")
    if action == "adopt":
        adopt(rows, args.yes, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
