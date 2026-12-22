"""Common selection rules for setup, Stow and read-only checks."""

import os
from pathlib import Path
import tomllib

SCRIPTS = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get("SUPPLEMENT_REPO", SCRIPTS.parent)).resolve()
DOT = ROOT / "dotfiles"
HOME = Path.home()
PROFILES = tomllib.loads((SCRIPTS / "profiles.toml").read_text())


def resolve(spec):
    names = []

    def add(name):
        if name not in PROFILES:
            raise SystemExit(f"Unknown profile: {name}")
        if name not in names:
            for dependency in PROFILES[name].get("requires", []):
                add(dependency)
            names.append(name)

    for item in spec.split(","):
        add(item)
    return names


def select(profile=None, package=None):
    available = {
        d.name
        for d in DOT.iterdir()
        if d.is_dir()
        and not d.is_symlink()
        and not d.name.startswith(".")
        and d.name != "bashrc"
    }
    if profile and package:
        raise SystemExit("Choose --profile or --package")
    if profile:
        names = {p for n in resolve(profile) for p in PROFILES[n].get("stow", [])}
    elif package:
        names = set(package.split(","))
    else:
        names = available
    if names - available:
        raise SystemExit(f"Unknown Stow packages: {sorted(names - available)}")
    return sorted(names)


def lines(path):
    return [
        s for line in path.read_text().splitlines() if (s := line.split("#")[0].strip())
    ]


def packages(names, manager):
    paths = [SCRIPTS / "packages" / n / (manager + ".txt") for n in names]
    return sorted({v for path in paths if path.is_file() for v in lines(path)})


def plugins():
    return [row.split() for row in lines(SCRIPTS / "packages/omarchy-plugins.txt")]


def desktops():
    roots = [
        HOME / ".local/share",
        Path("/usr/local/share"),
        Path("/usr/share"),
        Path("/usr/share/omarchy"),
    ]
    return {
        p.name
        for root in roots
        for p in (root / "applications").glob("*.desktop")
        if p.is_file()
    }


if __name__ == "__main__":
    import sys

    print(*select(*sys.argv[1:]), sep="\n")
