"""Integration tests against disposable homes; no package manager writes."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Workstation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.repo = self.root / "repo"
        self.src = self.repo / "dotfiles/kitty/.config/kitty"
        self.src.mkdir(parents=True)
        self.config = self.src / "kitty.conf"
        self.config.write_text("font_size 12\n")
        self.live = self.home / ".config/kitty/kitty.conf"
        self.env = dict(
            HOME=str(self.home),
            PATH="/usr/bin:/bin",
            SUPPLEMENT_REPO=str(self.repo),
            XDG_CONFIG_HOME=str(self.home / ".config"),
        )

    def call(self, command, *args, success=True):
        result = subprocess.run(
            [ROOT / f"scripts/{command}.sh", *args],
            env=self.env,
            text=True,
            capture_output=True,
            cwd=self.home,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr + result.stdout)
        return result.stdout

    def test_select_and_exclude_private_files(self):
        other = self.repo / "dotfiles/other/.unrelated"
        other.parent.mkdir()
        other.touch()
        for name in [
            "credentials.json",
            "hosts.yml",
            "config.local",
            "x.token",
            "x.pem",
            "x.key",
            "x.env",
        ]:
            (self.src / name).touch()
        for _ in range(2):
            self.call("stow", "--package", "kitty")
        self.assertEqual(list(self.live.parent.iterdir()), [self.live])
        self.assertFalse((self.home / ".unrelated").exists())
        self.assertTrue(self.live.is_symlink())
        self.call("stow", "--package", "../bad", success=False)

    def test_adopt_and_detect_replacement(self):
        self.live.parent.mkdir(parents=True)
        self.live.write_text("font_size 11\n")
        self.assertIn("MODIFIED", self.call("diff", "--package", "kitty"))
        self.call("adopt", "--package", "kitty", "--dry-run")
        self.assertFalse(self.live.is_symlink())
        self.call("adopt", "--package", "kitty", "--yes")
        self.assertEqual(self.config.read_text(), "font_size 11\n")
        self.assertEqual(self.live.resolve(), self.config)
        self.live.unlink()
        self.live.write_text("api_key=private-value\n")
        report = self.call("doctor", "--only", "stow", "--json", success=False)
        self.assertIn("MODIFIED", str(json.loads(report)))
        self.assertNotIn("private-value", report)
        self.call("adopt", "--package", "kitty", "--yes", success=False)
        self.assertEqual(self.config.read_text(), "font_size 11\n")

    def test_foreign_link(self):
        self.live.parent.mkdir(parents=True)
        self.live.symlink_to(self.home / "outside")
        self.assertIn("BROKEN", self.call("diff"))
        self.call("adopt", "--package", "kitty", "--yes", success=False)
        self.assertTrue(self.live.is_symlink())

    def test_setup_profiles_and_dry_run(self):
        self.env.pop("SUPPLEMENT_REPO")
        preview = self.call("setup", "--dry-run", "--profile", "development,ai")
        self.assertIn("go", preview)
        self.assertIn("linear", preview)
        self.assertNotIn("install-macos", preview)
        self.assertFalse(list(self.home.iterdir()))
        self.call("setup", "--profile", "bad", success=False)

    def test_clean_home(self):
        self.env.pop("SUPPLEMENT_REPO")
        (self.home / ".bashrc").touch()
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        for cmd in [
            "sudo",
            "pacman",
            "yay",
            "go",
            "mise",
            "curl",
            "systemctl",
            "omarchy",
        ]:
            path = bin_dir / cmd
            path.write_text('#!/bin/sh\ntouch "$HOME/unexpected"\nexit 1\n')
            path.chmod(0o755)
        self.env["PATH"] = f"{bin_dir}:/usr/bin:/bin"
        for _ in range(2):
            self.call("setup", "--profile", "core", "--no-pkg")
        self.assertFalse((self.home / "unexpected").exists())
        self.assertEqual((self.home / ".bashrc").read_text().count("source "), 1)
        self.assertTrue(self.live.is_symlink())
        self.assertFalse((self.home / ".local/bin/macos").exists())
        self.assertFalse((self.home / ".claude").exists())
        self.call("stow", "--profile", "virtualization")
        self.assertTrue((self.home / ".local/bin/macos").is_symlink())
        self.assertFalse((self.home / ".local/share/reims-ctl").exists())

    def test_macos_dispatch(self):
        self.env.pop("SUPPLEMENT_REPO")
        self.call("stow", "--package", "macos")
        ctl = self.home / ".local/bin/reims-ctl"
        ctl.write_text('#!/bin/sh\necho "$@"\n')
        ctl.chmod(0o755)
        for cmd, want in [
            ("", "start tahoe-gpu"),
            ("start", "start tahoe-gpu"),
            ("shutdown", "stop tahoe-gpu --timeout 0"),
            ("x86", "start tahoe-gpu"),
            ("x86 status", "show tahoe-gpu"),
            ("arm", "start macos-arm64"),
            ("arm status", "show macos-arm64"),
            ("arm shutdown", "stop macos-arm64 --timeout 0"),
        ]:
            self.assertEqual(
                subprocess.check_output(
                    [ctl.parent / "macos", *cmd.split()], env=self.env, text=True
                ).strip(),
                want,
            )
        for name, arch in [("tahoe", "x86"), ("arm64", "arm")]:
            entry = self.home / f".local/share/applications/macos-{name}.desktop"
            self.assertIn(f"Exec=macos {arch}", entry.read_text().splitlines())
        arm = ctl.with_name("reims-ctl-arm64")
        arm.write_text('#!/bin/sh\necho "arm-helper $@"\n')
        arm.chmod(0o755)
        for arch, expected in [
            ("arm", "arm-helper show macos-arm64"),
            ("x86", "show tahoe-gpu"),
        ]:
            self.assertEqual(
                subprocess.check_output(
                    [ctl.parent / "macos", arch, "status"], env=self.env, text=True
                ).strip(),
                expected,
            )

    def test_standard_config_only_twice(self):
        self.env.pop("SUPPLEMENT_REPO")
        (self.home / ".bashrc").touch()
        hypr = self.home / ".config/hypr/hyprland.lua"
        hypr.parent.mkdir(parents=True)
        hypr.touch()
        for _ in range(2):
            self.call("setup", "--no-pkg")
        self.assertEqual(hypr.read_text().count('require("hyprland_overrides")'), 1)
        self.assertFalse((self.home / ".local/bin/macos").exists())
        self.call("doctor", "--profile", "standard", "--only", "stow")
        self.live.unlink()
        self.live.write_text("keep this\n")
        self.call("setup", "--no-pkg", success=False)
        self.assertEqual(self.live.read_text(), "keep this\n")
        self.call("setup", "--no-pkg", "--replace")
        backups = self.home / ".local/state/supplement/backups"
        self.assertEqual(next(backups.rglob("kitty.conf")).read_text(), "keep this\n")

    def test_private_env_and_local_parent(self):
        (self.src / ".env.production").touch()
        (self.src / "settings.local.json").touch()
        (self.src / "hub.secret").touch()
        self.call("stow", "--package", "kitty")
        self.assertEqual(list(self.live.parent.iterdir()), [self.live])
        self.live.unlink()
        self.live.write_text('{"api_key": "private-value"}')
        self.call("adopt", "--package", "kitty", "--yes", success=False)

    def test_reims_requires_explicit_selection(self):
        self.env.pop("SUPPLEMENT_REPO")
        self.assertNotIn(
            "install-macos", self.call("setup", "--profile", "full", "--dry-run")
        )
        self.call("setup", "--no-pkg", "--cleanup", success=False)
        self.call("setup", "--with-reims", "--no-pkg", success=False)
        self.assertFalse(list(self.home.iterdir()))


if __name__ == "__main__":
    unittest.main()
