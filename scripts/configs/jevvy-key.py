#!/usr/bin/env python3
"""Save a Console API key privately and apply it to the OpenCode service."""

import getpass
import json
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
import warnings


def write_private(path, text):
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(text)
            temporary.close()
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)


def main():
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    if (
        (config_home / "opencode")
        .resolve()
        .is_relative_to(Path(__file__).resolve().parents[2])
    ):
        raise SystemExit("Keep OpenCode credentials outside the checkout")
    env_file = config_home / "opencode/jevvy.env"
    env_file.parent.mkdir(parents=True, exist_ok=True)
    service_file = config_home / "opencode/service.json"
    prefix = "OPENCODE_API_KEY="

    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass(
            "Paste your OpenCode Console API key (hidden), then press Enter: "
        ).strip()

    if not key and env_file.is_file():
        key = env_file.read_text().strip().removeprefix(prefix)
    if not key or any(character.isspace() for character in key):
        raise SystemExit("No valid key entered; nothing changed.")

    settings = json.loads(service_file.read_text()) if service_file.exists() else {}
    settings.setdefault("env", {})["OPENCODE_API_KEY"] = key
    write_private(env_file, f"{prefix}{key}\n")
    service_file.parent.mkdir(parents=True, exist_ok=True)
    write_private(service_file, json.dumps(settings, indent=2) + "\n")
    print("Key saved privately. Applying OpenCode service settings…", flush=True)
    subprocess.run(["opencode", "service", "restart"], check=True)
    subprocess.run(
        ["opencode", "plugin", "list"], stdout=subprocess.DEVNULL, check=True
    )
    status = subprocess.check_output(
        [
            "opencode",
            "api",
            "post",
            "/api/rpc/jevvy.permissions.control/get",
            "--data",
            "{}",
        ],
        text=True,
    )
    if problem := json.loads(status)["output"].get("problem"):
        raise SystemExit(f"Jevvy still needs setup: {problem}")
    print("Jevvy can read the Console key.")


if __name__ == "__main__":
    main()
