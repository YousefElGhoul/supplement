#!/usr/bin/env python3
"""Exercise the Token Monitor installer without using the network or user services."""

import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock


REPO = Path(__file__).resolve().parents[2]
INSTALLER = REPO / "scripts/configs/install-token-monitor.sh"
LAUNCHER = REPO / "dotfiles/token-monitor/.local/bin/token-monitor-agent"
SET_SECRET = REPO / "scripts/configs/set-token-monitor-secret.sh"
FIRST_REVISION = "084e143a7acd00d088b8ba7ee6c7b115fef8ec5d"
OMARCHY_ADAPTER = (
    REPO / "dotfiles/token-monitor/.local/bin/token-monitor-omarchy-update"
)


class TokenMonitorTests(unittest.TestCase):
    def test_omarchy_projects_shared_quota_without_resetting_observation_time(self):
        project = runpy.run_path(str(OMARCHY_ADAPTER))["project"]
        record = project(
            "claude",
            "Claude Code",
            [
                {
                    "status": "sourceRateLimited",
                    "updatedAt": "2026-11-25T00:00:00Z",
                    "windows": [{"kind": "weekly", "remainingPercent": 25}],
                }
            ],
            {"today": {"clients": {"claude": 42}}},
        )
        self.assertTrue(record["limitsStale"])
        self.assertEqual(record["limitsFetchedAt"], 1795564800000)
        self.assertEqual(record["limits"][0]["percent"], 0.75)
        self.assertEqual(record["todayTotalTokens"], 42)

    def test_omarchy_maps_reset_credits_to_provider_and_account_records(self):
        project = runpy.run_path(str(OMARCHY_ADAPTER))["project"]
        expiry = "2026-12-01T00:00:00Z"
        credits = {"availableCount": 2, "nextExpiresAt": expiry}
        record = project(
            "codex",
            "Codex",
            [
                {"status": "ok", "accountKey": "one", "resetCredits": credits},
                {
                    "status": "ok",
                    "accountKey": "two",
                    "resetCredits": {"availableCount": 0},
                },
            ],
        )
        self.assertEqual(
            record["resetCredits"], {"available": 2, "nextExpiresAt": expiry}
        )
        self.assertEqual(record["accounts"][1]["resetCredits"]["available"], 0)

    def test_omarchy_refresh_flags_request_the_local_agent(self):
        module = runpy.run_path(str(OMARCHY_ADAPTER))
        refresh_kind = module["refresh_kind"]
        self.assertIsNone(refresh_kind([], {"claude"}))
        self.assertEqual(refresh_kind(["--limits-only"], {"claude"}), "limits")
        self.assertEqual(refresh_kind(["--force"], {"claude"}), "full")
        self.assertEqual(refresh_kind(["--force", "--limits-only"], {"claude"}), "full")
        self.assertIsNone(refresh_kind(["--force"], set()))

        calls = []
        with mock.patch.object(
            module["subprocess"],
            "run",
            side_effect=lambda command, **options: calls.append((command, options)),
        ):
            module["request_refresh"](True)
            module["request_refresh"](False)
        self.assertEqual(calls[0][0][-1], "--limits-only")
        self.assertEqual(calls[0][1]["timeout"], 20)
        self.assertNotIn("--limits-only", calls[1][0])

        with mock.patch.object(
            module["subprocess"],
            "run",
            side_effect=subprocess.TimeoutExpired("refresh", 20),
        ):
            module["request_refresh"](True)

    def test_omarchy_patches_executable_paths_and_rejects_an_unknown_command(self):
        source = self.root / "upstream"
        source.mkdir()
        (source / "manifest.json").write_text(
            '{"id":"omarchy.agents","barWidget":{"aliases":[]}}'
        )
        main = """// omarchy-agent-usage-update is documented here
onTriggered: root.runUpdate(root.nearLimit ? "limits" : "normal")
var command = ["omarchy-agent-usage-update"]
if (kind === "limits") command.push("--limits-only")
if (kind === "force" || root.pendingUpdateKind === "") root.pendingUpdateKind = kind
"""
        (source / "Main.qml").write_text(main)
        (source / "Panel.qml").write_text("""
  ipcTarget: "omarchy.agents"
  readonly property bool starterShown: indexShown && starterAgentReady
  function renameAccount(p, account, label) {}
  function useAccount(p, account) {}
""")
        (source / "Agent.qml").touch()
        installer = INSTALLER.with_name("install-token-monitor-omarchy.sh").read_text()
        installer = installer.replace(
            "/usr/share/omarchy/shell/plugins/agents", str(source)
        )
        target = (
            Path(self.env["XDG_CONFIG_HOME"])
            / "omarchy/plugins/ghoul.token-monitor-agents"
        )
        result = subprocess.run(
            ["bash"], input=installer, env=self.env, text=True, capture_output=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        patched = (target / "Main.qml").read_text()
        self.assertIn("token-monitor-omarchy-update", patched)
        self.assertIn('command.push("--hub-only")', patched)
        (source / "Main.qml").write_text(
            main + 'var other = ["omarchy-agent-usage-update"]\n'
        )
        result = subprocess.run(
            ["bash"], input=installer, env=self.env, text=True, capture_output=True
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((target / "Main.qml").read_text(), patched)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="/tmp/opencode")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        home, bin_dir = self.root / "home", self.root / "bin"
        home.mkdir()
        bin_dir.mkdir()
        self.log = self.root / "calls"
        self.env = {
            **os.environ,
            "HOME": str(home),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CALLS": str(self.log),
        }
        self.install_dir = self.root / "data/supplement/token-monitor"
        self.current = self.install_dir / "current"
        self.secret = home / ".config/token-monitor/hub.secret"
        self.history = home / ".config/Token Monitor/session-usage-archive.sqlite"
        for file in (self.secret, self.history):
            file.parent.mkdir(parents=True)
            file.write_text("preserve me")
        mocks = {
            "git": """
case "$1" in
  -C)
    if [[ "$3" == rev-parse ]]; then cat "$2/revision"; fi
    ;;
  ls-remote) printf '%s\\trefs/heads/main\\n' "$NEXT_REVISION" ;;
  clone)
    dest=${!#}
    mkdir -p "$dest/.git" "$dest/src/agent"
    touch "$dest/src/agent/agent.js"
    printf '%s\\n' "$6" > "$dest/revision"
    ;;
  apply) : ;;
  *) exit 1 ;;
esac
""",
            "mise": "[[ ${FAIL_MISE:-0} != 1 ]]",
            "systemctl": '[[ "$*" != *try-restart* || ${FAIL_RESTART:-0} != 1 ]]',
            "stow": ":",
        }
        for command, body in mocks.items():
            stub = bin_dir / command
            stub.write_text(
                f'#!/usr/bin/env bash\nprintf "%s\\n" "{command} $*" >> "$CALLS"\n'
                f"{body}\n"
            )
            stub.chmod(0o755)

    def install(self, *args, installer=INSTALLER, **env):
        return subprocess.run(
            ["bash", str(installer), *args],
            env={**self.env, **env},
            capture_output=True,
            text=True,
        )

    def test_dry_run_never_calls_external_install_tools(self):
        result = self.install("--dry-run", "--update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[dry-run]", result.stdout)
        self.assertFalse(self.install_dir.exists())
        self.assertFalse(self.log.exists())

    def test_launcher_requires_a_nonblank_systemd_credential(self):
        credentials = self.root / "credentials"
        credentials.mkdir()
        (credentials / "hub.secret").write_text(" \n")
        result = subprocess.run(
            ["bash", str(LAUNCHER)],
            env={**self.env, "CREDENTIALS_DIRECTORY": str(credentials)},
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 78)
        self.assertIn("hub secret is blank", result.stderr)
        self.assertFalse(self.log.exists())

    def test_secret_script_creates_private_file_once(self):
        self.secret.unlink()

        def save(secret):
            return subprocess.run(
                ["bash", str(SET_SECRET)],
                input=secret + "\n",
                env=self.env,
                capture_output=True,
                text=True,
            )

        self.assertNotEqual(save(" ").returncode, 0)
        self.assertFalse(self.secret.exists())
        result = save("test-secret")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("test-secret", result.stdout + result.stderr)
        self.assertEqual(self.secret.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(save("replacement").returncode, 0)
        self.assertEqual(self.secret.read_text(), "test-secret\n")

    def test_install_and_update_preserve_credentials_and_history(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        original = self.current.resolve()
        self.assertEqual((original / "revision").read_text().strip(), FIRST_REVISION)
        calls = self.log.read_text()
        self.assertIn("npm ci --omit=dev --include=optional", calls)
        self.assertIn("node scripts/ensure-vendored-tokscale.js", calls)
        self.assertNotIn("try-restart", calls)
        self.assertEqual(self.install().returncode, 0)
        self.assertEqual(self.current.resolve(), original)
        self.assertEqual(self.log.read_text().count("git clone"), 1)

        revision = "b" * 40
        result = self.install("--update", NEXT_REVISION=revision, FAIL_MISE="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.current.resolve(), original)
        self.assertEqual(list(self.install_dir.glob("release.*")), [original])
        self.assertNotIn("try-restart", self.log.read_text())

        result = self.install("--update", NEXT_REVISION=revision)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.current.resolve(), original)
        self.assertEqual((self.current / "revision").read_text().strip(), revision)
        self.assertTrue(original.exists())
        self.assertIn(
            "systemctl --user try-restart token-monitor.service", self.log.read_text()
        )
        self.assertEqual(self.secret.read_text(), "preserve me")
        self.assertEqual(self.history.read_text(), "preserve me")

    def test_patch_upgrade_builds_new_release_without_touching_installed_files(self):
        configs = self.root / "repo/scripts/configs"
        configs.mkdir(parents=True)
        for name in (
            "install-token-monitor.sh",
            "install-token-monitor-omarchy.sh",
            "token-monitor-refresh.patch",
            "token-monitor-quota.patch",
        ):
            shutil.copyfile(INSTALLER.parent / name, configs / name)
        installer = configs / INSTALLER.name
        self.assertEqual(self.install(installer=installer).returncode, 0)
        original = self.current.resolve()
        original_agent = original / "src/agent/agent.js"
        original_agent.write_text("local change")
        with (configs / "token-monitor-refresh.patch").open("a") as patch:
            patch.write("\n")
        result = self.install(installer=installer)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.current.resolve(), original)
        self.assertEqual(original_agent.read_text(), "local change")
        self.assertEqual(
            (self.current / "revision").read_text().strip(), FIRST_REVISION
        )

    def test_check_and_rollback_keep_active_release_on_failure(self):
        revision = "b" * 40
        self.assertEqual(self.install().returncode, 0)
        original = self.current.resolve()
        result = self.install("--check-update", NEXT_REVISION=revision)
        self.assertIn(revision, result.stdout)
        self.assertEqual(self.current.resolve(), original)
        result = self.install("--update", NEXT_REVISION=revision, FAIL_RESTART="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.current.resolve(), original)
        self.assertEqual(self.install("--update", NEXT_REVISION=revision).returncode, 0)
        self.assertNotEqual(self.current.resolve(), original)
        self.assertEqual(self.install("--rollback").returncode, 0)
        self.assertEqual(self.current.resolve(), original)
        self.assertEqual(self.secret.read_text(), "preserve me")
        self.assertEqual(self.history.read_text(), "preserve me")


if __name__ == "__main__":
    unittest.main()
