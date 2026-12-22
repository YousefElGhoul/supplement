"""Check distributable files only, including new files before staging."""

import json
from pathlib import Path
import re
import subprocess as sp
import tomllib
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from profiles import ROOT, PROFILES, select, resolve, packages

assert select("full") == select(), "Every Stow package needs a profile"
assert not set(packages(resolve("full"), "pacman")) & set(
    packages(resolve("full"), "yay")
)
tools = tomllib.loads((ROOT / "dotfiles/mise/.config/mise/config.toml").read_text())[
    "tools"
]
assert set(tools) == {
    t for profile in PROFILES.values() for t in profile.get("tools", [])
}
units = []
paths = sp.check_output(
    ["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT
)
for entry in paths.decode().split("\0"):
    path = ROOT / entry
    if not path.is_file() or not entry.startswith(("scripts/", "dotfiles/")):
        continue
    suffix = path.suffix
    if suffix in (".json", ".jsonc"):
        text = path.read_text()
        if suffix == ".jsonc" or "/zed/" in entry:
            # These settings use whole-line comments and trailing commas.
            text = re.sub(r"(?m)^\s*//.*$", "", text)
            text = re.sub(r",(\s*[}\]])", r"\1", text)
        json.loads(text)
    elif suffix in (".yml", ".yaml"):
        yaml.safe_load(path.read_text())
    elif suffix == ".toml":
        tomllib.loads(path.read_text())
    elif suffix == ".lua":
        sp.run(["luac", "-p", path], check=True)
    elif suffix == ".desktop":
        sp.run(["desktop-file-validate", path], check=True)
    elif suffix in (".service", ".timer", ".path"):
        units.append(path)
    elif suffix == ".sh" or path.read_bytes()[:32].startswith(
        (b"#!/bin/bash", b"#!/usr/bin/env bash")
    ):
        sp.run(["bash", "-n", path], check=True)
if units:
    sp.run(["systemd-analyze", "--user", "verify", *units], check=True)
print("Manifest and configuration checks passed")
