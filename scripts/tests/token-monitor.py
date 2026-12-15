#!/usr/bin/env python3
"""Exercise the Token Monitor installer without using the network or user services."""

import json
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
STOCK_COLLECTOR = Path("/usr/bin/omarchy-agent-usage-update")
NOW = 1795564800000  # 2026-11-25T00:00:00Z


class TokenMonitorTests(unittest.TestCase):
    @staticmethod
    def quota_view(*providers, usage=None):
        return {"version": 3, "generatedAt": NOW, "providers": list(providers), "usage": usage or {}}

    @staticmethod
    def view_account(windows, **extra):
        return {"label": None, "plan": "Max", "observedAt": NOW - 60000, "staleAt": NOW + 60000,
                "notice": None, "resetCredits": None, "windows": windows, **extra}

    @staticmethod
    def view_window(**extra):
        return {"kind": "weekly", "label": "7d", "title": "weekly", "length": 10080 * 60000,
                "usedPercent": 75, "leftPercent": 25, "resetAt": NOW + 3600000,
                "startAt": NOW - 10080 * 60000 + 3600000, "notStarted": False, "forecast": None, **extra}

    def test_omarchy_renders_the_worker_view_without_resetting_observation_time(self):
        project = runpy.run_path(str(OMARCHY_ADAPTER))["project"]
        view = self.quota_view(
            {"id": "claude", "name": "Claude Code", "accounts": [self.view_account(
                [self.view_window(), self.view_window(kind="session", label="5h", title="session",
                                                      length=300 * 60000, usedPercent=0, notStarted=True)],
                notice="Quota check rate limited")]},
            usage={"today": {"clients": {"claude": 42}}, "topModel": "hub-winner"},
        )
        record = project("claude", view, now=NOW)
        self.assertEqual(record["name"], "Claude Code")
        self.assertFalse(record["limitsStale"])
        self.assertEqual(record["limitsFetchedAt"], NOW - 60000)
        self.assertEqual(record["tierLabel"], "Max")
        self.assertEqual(record["usageStatusText"], "Quota check rate limited")
        weekly, session = record["limits"]
        self.assertEqual(weekly["percent"], 0.75)
        self.assertEqual(weekly["windowMinutes"], 10080)
        self.assertEqual(weekly["resetsAt"], "2026-11-25T01:00:00.000Z")
        self.assertTrue(session["notStarted"])
        self.assertEqual(record["todayTotalTokens"], 42)
        self.assertEqual(record["hubTopModel"], "hub-winner")
        self.assertTrue(project("claude", view, now=NOW + 60000)["limitsStale"])

    def test_omarchy_shows_the_forecast_carried_on_its_window(self):
        project = runpy.run_path(str(OMARCHY_ADAPTER))["project"]
        forecast = {"runsOutAt": NOW + 2700000, "validUntil": NOW + 900000}
        view = self.quota_view({"id": "codex", "name": "Codex", "accounts": [
            self.view_account([self.view_window(forecast=forecast), self.view_window()])]})
        limits = project("codex", view, now=NOW)["limits"]
        self.assertEqual(limits[0]["forecastAt"], forecast["runsOutAt"])
        self.assertEqual(limits[0]["forecastFreshUntil"], forecast["validUntil"])
        self.assertNotIn("forecastAt", limits[1])

    def test_omarchy_keeps_last_known_readings_when_the_worker_is_unreachable(self):
        project = runpy.run_path(str(OMARCHY_ADAPTER))["project"]
        view = self.quota_view({"id": "claude", "name": "Claude Code",
                                "accounts": [self.view_account([self.view_window()])]})
        record = project("claude", view, now=NOW, offline=True)
        self.assertEqual(record["limits"][0]["percent"], 0.75)
        self.assertEqual(record["usageStatusText"], "Companion Worker unavailable")
        empty = project("codex", None, now=NOW, offline=True)
        self.assertEqual(empty["limits"], [])
        self.assertTrue(empty["limitsStale"])
        self.assertEqual(empty["usageStatusText"], "Companion Worker unavailable")

    def test_omarchy_falls_back_to_the_cached_view(self):
        module = runpy.run_path(str(OMARCHY_ADAPTER))
        view = self.quota_view({"id": "claude", "name": "Claude Code",
                                "accounts": [self.view_account([self.view_window()])]})
        records = {}
        update = module["update_view"]
        globals_ = update.__globals__
        with mock.patch.dict(globals_, {
            "fetch_view": lambda fresh: view,
            "VIEW_CACHE": self.root / "view.json",
            "write_record": lambda provider, record: records.update({provider: record}),
        }):
            update({"claude"}, None)
            globals_["fetch_view"] = mock.Mock(side_effect=OSError("offline"))
            update({"claude"}, None)
        self.assertEqual(records["claude"]["limits"][0]["percent"], 0.75)
        self.assertEqual(records["claude"]["usageStatusText"], "Companion Worker unavailable")

    def test_open_code_is_usage_only_even_if_the_hub_retains_quota(self):
        project = runpy.run_path(str(OMARCHY_ADAPTER))["project"]
        view = self.quota_view(
            {"id": "opencode", "name": "OpenCode", "accounts": [self.view_account([self.view_window()])]},
            usage={"today": {"clients": {"opencode": 500}}, "topModel": "model-a"},
        )
        record = project("opencode", view, {"todayTotalTokens": 42}, now=NOW)
        self.assertTrue(record["ready"])
        self.assertEqual(record["todayTotalTokens"], 42)
        self.assertEqual(record["tierLabel"], "Usage only")
        self.assertEqual(record["limits"], [])
        self.assertEqual(record["usageStatusText"], "")
        self.assertEqual(record["hubTopModel"], "model-a")
        self.assertTrue(project("opencode", self.quota_view(), {"modelUsage": {"model-a": {"inputTokens": 42}}})["ready"])
        self.assertFalse(project("opencode", view)["ready"])
        self.assertTrue(project("opencode", self.quota_view(usage={"allTime": {"clients": {"opencode": 1}}}), {})["ready"])

    def test_open_code_client_activity_does_not_count_as_provider_tokens(self):
        project = runpy.run_path(str(OMARCHY_ADAPTER))["project"]
        view = self.quota_view(usage={"today": {"clients": {"opencode": 500}}})
        record = project("opencode", view, {"todayTotalTokens": 0})
        self.assertTrue(record["ready"])
        self.assertEqual(record["todayTotalTokens"], 0)

    def test_omarchy_maps_reset_credits_to_provider_and_account_records(self):
        project = runpy.run_path(str(OMARCHY_ADAPTER))["project"]
        expiry = "2026-12-01T00:00:00Z"
        view = self.quota_view({"id": "codex", "name": "Codex", "accounts": [
            self.view_account([], label="One", resetCredits={"available": 2, "nextExpiresAt": expiry}),
            self.view_account([], label="Two", resetCredits={"available": 0, "nextExpiresAt": None}),
        ]})
        record = project("codex", view, now=NOW)
        self.assertEqual(record["resetCredits"], {"available": 2, "nextExpiresAt": expiry})
        self.assertEqual([account["label"] for account in record["accounts"]], ["One", "Two"])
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
        source = source / "agents"
        source.mkdir(parents=True)
        (source / "manifest.json").write_text(
            '{"id":"omarchy.agents","barWidget":{"aliases":[]}}'
        )
        main = """// omarchy-agent-usage-update is documented here
onTriggered: root.runUpdate(root.nearLimit ? "limits" : "normal")
var command = ["omarchy-agent-usage-update"]
  function refresh() { refreshAll(true) }
    updateProcess.command = updateCommand(kind, agentIds)
property string usageDir: home + "/omarchy/agents/usage"
property string orderPath: home + "/omarchy/agents/order.json"
function providerEnabled(id) {
ready: record.ready === true || synced,
if (kind === "limits") command.push("--limits-only")
if (kind === "force" || root.pendingUpdateKind === "") root.pendingUpdateKind = kind
"""
        (source / "Main.qml").write_text(main)
        (source / "Panel.qml").write_text("""
import "../panels/elsewhen/Model.js" as Reorder
import "../panels/tailscale" as Tailscale
  ipcTarget: "omarchy.agents"
  moduleName: "omarchy.agents"
  manageIpc: false
  text: "󱚣"
  title: Commons.I18n.t("agents.title")
  meta: root.heroPhrase
  running: root.opened && root.summaryPhrases.length > 1 && root.indexShown
    if (instructionsShown) hero.push({ kind: "instructions", index: 0 })
    if (!target) refreshNow()
            trailingControl: Component {
              HeroButton {}
            }
          }
  function planLabel(p) {
  readonly property bool addButtonShown: !blankSlate || !picking
  function lineStop(p) {
        var line = []
        if (removable(providers[p]))
        id: sectionActions
    readonly property bool alarming: window && window.percent >= 0.9
      if (percent >= 0) out.push(limitWindow(entry.label, percent, entry.resetsAt, entry.title))
    readonly property real resetMs: root.resetMsFor(window)
        if (compact.stale)
      text: "00h 00m"
      text: compact.resetMs > 0 ? root.formatDuration(compact.resetMs) : ""
    property var markers: []
    Repeater {
      model: meter.markers
      value: compact.window ? compact.window.percent : -1
      alarming: compact.alarming
      markers: compact.scoped
      text: compact.window ? root.windowDisplayTitle(compact.window.title) : ""
  readonly property bool starterShown: indexShown && starterAgentReady
  function renameAccount(p, account, label) { Util.execArgv(["omarchy-agent-account-rename", label]) }
  function useAccount(p, account) { Util.execArgv(["omarchy-agent-account-use", account]) }
  function addAccount(p) { Util.execArgv(["omarchy-agent-account-add", p]) }
""")
        (source / "Agent.qml").touch()
        for dependency in ("elsewhen/Model.js", "tailscale/TailscaleIcon.qml"):
            path = source.parent / "panels" / dependency
            path.parent.mkdir(parents=True)
            path.write_text(f"// {dependency}\n")
        collector = source / "collector"
        collector.write_text(
            'USAGE_DIR="$HOME/.local/state/omarchy/agents/usage"\n'
            "# Fresh limits are when an account near a limit gets announced.\n"
            "exit $status\n"
        )
        installer = INSTALLER.with_name("install-token-monitor-omarchy.sh").read_text()
        installer = installer.replace(
            "/usr/share/omarchy/shell/plugins/agents", str(source)
        ).replace("/usr/bin/omarchy-agent-usage-update", str(collector))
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
        panel = (target / "Panel.qml").read_text()
        self.assertIn('import "upstream/Reorder.js" as Reorder', panel)
        self.assertIn('import "upstream" as Tailscale', panel)
        self.assertTrue((target / "upstream/Reorder.js").is_file())
        self.assertTrue((target / "upstream/TailscaleIcon.qml").is_file())
        self.assertIn("visible: !root.hubRow(section.provider)", panel)
        self.assertIn(
            '["claude", "codex", "opencode"].indexOf(provider.providerId)', panel
        )
        self.assertIn("property bool addButtonShown: false", panel)
        self.assertIn("running: false", panel)
        self.assertIn("id: refreshButton", panel)
        self.assertIn("running: refreshButton.spinning", panel)
        self.assertIn("ctx.arc(width / 2, height / 2", panel)
        self.assertIn("root.clamp(1 - window.percent, 0, 1)", panel)
        self.assertIn("value: compact.window ? compact.remaining : -1", panel)
        self.assertIn(
            "resetMs > 0 && resetMs <= duration ? resetMs / duration : -1", panel
        )
        self.assertIn("evenLeft: compact.evenLeft", panel)
        self.assertIn(
            'text: compact.window ? root.windowDisplayTitle(compact.window.title) : ""',
            panel,
        )
        self.assertIn('if (id === "copilot") return false', patched)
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
            "XDG_STATE_HOME": str(self.root / "state"),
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

    @unittest.skipUnless(STOCK_COLLECTOR.is_file(), "requires installed Omarchy")
    def test_omarchy_usage_isolation(self):
        state = Path(self.env["XDG_STATE_HOME"])
        stock = state / "omarchy/agents/usage"
        private = state / "token-monitor/agents/usage"
        layout = Path(self.env["XDG_CONFIG_HOME"]) / "omarchy/shell.json"
        layout.parent.mkdir(parents=True)
        layout.write_text('{"bar":{"layout":{"right":[{"id":"omarchy.agents"}]}}}\n')
        stock.mkdir(parents=True)
        (stock / "claude.json").write_text('{"id":"claude","todayTotalTokens":42}\n')
        (stock.parent / "order.json").write_text('["claude"]\n')
        for _ in range(2):
            result = self.install()
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"omarchy.agents"', layout.read_text())
        self.assertEqual((private.parent / "order.json").read_text(), '["claude"]\n')

        plugin = layout.parent / "plugins/ghoul.token-monitor-agents"
        manifest = json.loads((plugin / "manifest.json").read_text())
        self.assertEqual(manifest["name"], "Token Monitor")
        self.assertEqual(manifest["barWidget"]["displayName"], "Token Monitor")
        panel = (plugin / "Panel.qml").read_text()
        self.assertIn('text: "󰄨"', panel)
        self.assertRegex(panel, r'(?:title:|:)\s*"Token Monitor"')
        self.assertIn(
            '"/token-monitor/agents/usage"', (plugin / "Main.qml").read_text()
        )
        shim = plugin / "bin/omarchy-agent-usage-update"
        shim.readlink().parent.mkdir(parents=True)
        shim.readlink().symlink_to(OMARCHY_ADAPTER)
        omarchy = self.root / "omarchy"
        collectors = omarchy / "bin"
        collectors.mkdir(parents=True)
        provider = collectors / "omarchy-agent-usage-grok"
        provider.write_text("#!/bin/sh\nprintf '%s\\n' '{\"id\":\"grok\"}'\n")
        provider.chmod(0o755)
        accounts = stock.parent / "accounts"
        accounts.mkdir()
        (accounts / "grok.json").write_text("{}")
        account_state = collectors / "omarchy-agent-account-state"
        account_state.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\n')
        account_state.chmod(0o755)
        env = {**self.env, "OMARCHY_PATH": str(omarchy)}

        # With no Worker configured or cached view, the fallback keeps private records only.
        (private / "claude.json").write_text('{"id":"claude","todayTotalTokens":5}\n')
        subprocess.run([str(shim)], env=env, check=True)
        self.assertEqual(
            json.loads((private / "grok.json").read_text()), {"id": "grok"}
        )
        self.assertFalse((stock / "grok.json").exists())
        self.assertNotRegex(self.log.read_text(), r"(?m)^(?:autoswitch|alert) grok$")
        private_claude = json.loads((private / "claude.json").read_text())
        self.assertEqual(private_claude["todayTotalTokens"], 5)
        self.assertTrue(private_claude["limitsStale"])
        self.assertEqual(
            json.loads((stock / "claude.json").read_text())["todayTotalTokens"], 42
        )

        (private / "grok.json").unlink()
        subprocess.run([str(STOCK_COLLECTOR), "grok"], env=env, check=True)
        self.assertTrue((stock / "grok.json").exists())
        self.assertFalse((private / "grok.json").exists())
        self.assertRegex(self.log.read_text(), r"(?m)^(?:autoswitch|alert) grok$")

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
            "token-monitor-attribution.patch",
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
