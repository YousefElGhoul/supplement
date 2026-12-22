"""Inspect managed files without reading or printing secret values."""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from profiles import DOT, HOME

PRIVATE = re.compile(
    r"(?:.*\.env|.+\.local)(?:\..*)?|.*\.(?:token|key|pem|secret)|credentials\.json|hosts\.yml"
)
SECRET = re.compile(
    rb"""(?im)(?:^|[,{])\s*["']?(?:api[_-]?key|(?:access[_-]?)?token|password|client_secret|secret|authorization|proxy)["']?\s*[:=]\s*(?![ \t]*(?:""|null|$))\S"""
)


def files(names):
    for name in names:
        base = DOT / name
        if name == "herdr-app":
            # This package owns a directory symlink containing mutable state.
            yield name, base / ".config/herdr-app", HOME / ".config/herdr-app"
            continue
        for src in sorted(base.rglob("*")):
            rel = src.relative_to(base)
            if src.name == "LICENSE":
                continue
            if any(PRIVATE.fullmatch(p) for p in rel.parts):
                continue
            if src.is_symlink():
                raise SystemExit(f"Unexpected repository link: {rel}")
            if src.is_file():
                yield name, src, HOME / rel


def status(src, dest):
    if dest.is_symlink() and not dest.exists():
        return "BROKEN"
    if dest.resolve() == src.resolve():
        return "LINKED"
    if dest.is_symlink() or dest.parent.resolve() != dest.parent:
        return "FOREIGN"
    if not dest.exists():
        return "MISSING"
    if not dest.is_file() or not src.is_file():
        return "CONFLICT"
    return "IDENTICAL" if src.read_bytes() == dest.read_bytes() else "MODIFIED"


def inspect(names):
    for pkg, src, dest in files(names):
        yield pkg, src, dest, status(src, dest)


def check_portable(path, data):
    if SECRET.search(data) or b"-----BEGIN PRIVATE KEY" in data or b"/home/" in data:
        raise SystemExit(f"Review private or machine-specific settings in {path}")
    if path == HOME / ".config/git/config" and (
        re.search(rb"(?im)^\s*\[(?:user|credential|url|http)\b", data)
        or not re.search(rb"(?im)^\s*path\s*=\s*config\.local\s*$", data)
    ):
        raise SystemExit(
            "Move identity, credentials and remotes into config.local first"
        )
    if not shutil.which("gitleaks"):
        raise SystemExit("Install gitleaks before adopting files")
    if subprocess.run(
        ["gitleaks", "stdin", "--redact", "--no-banner"],
        input=data,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode:
        raise SystemExit(f"Secret check failed for {path}")


def replace(path, data, mode):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    try:
        os.chmod(f.name, mode & 0o777)
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def adopt(rows, yes, dry):
    changes = []
    for _, src, dest, state in rows:
        if state == "LINKED":
            continue
        if state not in ("MODIFIED", "IDENTICAL"):
            raise SystemExit(f"Cannot adopt {state} target: {dest}")
        data = dest.read_bytes()
        if state == "MODIFIED":
            check_portable(dest, data)
        changes.append((src, dest, data, src.read_bytes(), src.stat().st_mode))
    if not changes or dry:
        return
    if (
        not yes
        and input("Copy these live files into Supplement and relink? [y/N] ").lower()
        != "y"
    ):
        raise SystemExit("Cancelled")
    state = Path(os.getenv("XDG_STATE_HOME") or HOME / ".local/state")
    parent = state / "supplement/backups"
    parent.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="adopt-", dir=parent))
    print(f"Previous repository files: {backup}")
    for src, dest, data, old, mode in changes:
        if dest.is_symlink() or dest.read_bytes() != data or src.read_bytes() != old:
            raise SystemExit(f"File changed during review: {dest}")
        saved = backup / src.relative_to(DOT)
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, saved)
        if data != old:
            replace(src, data, mode)
        with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
            link = Path(temp) / "link"
            link.symlink_to(os.path.relpath(src, dest.parent))
            os.replace(link, dest)
        if status(src, dest) != "LINKED":
            raise SystemExit(f"Relink failed: {dest}")
