#!/usr/bin/env bash
set -euo pipefail

# Build a private clone from the installed Omarchy version, not a vendored
# copy of its UI. Refuse unknown upstream versions rather than reenable probes.
python3 - <<'PY'
import json
import os
from pathlib import Path
import re
import tempfile

source = Path("/usr/share/omarchy/shell/plugins/agents")
if not source.is_dir():
    raise SystemExit(0)
home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "omarchy"
target = home / "plugins/ghoul.token-monitor-agents"
manifest = json.loads((source / "manifest.json").read_text())
if manifest["id"] != "omarchy.agents":
    raise SystemExit("Unrecognized Omarchy Agents manifest")
files = {}
imports = {}
helper = Path.home() / ".local/bin/token-monitor-omarchy-update"
state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
collector = Path("/usr/bin/omarchy-agent-usage-update").read_text()
collector, count = re.subn(r'(?m)^USAGE_DIR="([^\n]+?)/omarchy/agents/usage"$',
                           r'USAGE_DIR="\1/token-monitor/agents/usage"', collector)
if count != 1:
    raise SystemExit("Unrecognized Omarchy Agents collector output path")
# The stock panel owns its own account alerts and account switching.
collector, count = re.subn(r"(?ms)^# Fresh limits are when .*?(?=^exit \$status$)", "", collector)
if count != 1:
    raise SystemExit("Unrecognized Omarchy Agents account alert block")

def replace_once(body, old, new, name):
    if body.count(old) != 1:
        raise SystemExit(f"Unrecognized Omarchy Agents {name}")
    return body.replace(old, new, 1)

for name in ("Main.qml", "Panel.qml", "Agent.qml"):
    body = (source / name).read_text()
    if name == "Main.qml":
        for suffix in ("usage", "order.json"):
            body = replace_once(body, f'"/omarchy/agents/{suffix}"',
                                f'"/token-monitor/agents/{suffix}"', "private panel state")
        body = replace_once(body, 'var command = ["omarchy-agent-usage-update"]',
                            f'var command = [{json.dumps(str(helper))}]', "refresh command")
        timer = 'onTriggered: root.runUpdate(root.nearLimit ? "limits" : "normal")'
        body = replace_once(body, timer, timer.replace('"limits"', '"cached-limits"'), "refresh timer")
        body = replace_once(body, 'if (kind === "limits") command.push("--limits-only")',
                            'if (kind === "limits" || kind === "cached-limits") command.push("--limits-only")\n'
                            '    if (kind === "cached-limits") command.push("--hub-only")', "refresh flags")
        body = replace_once(body, 'if (kind === "force" || root.pendingUpdateKind === "")',
                            'if (kind === "force" || root.pendingUpdateKind === "" ||\n'
                            '          (kind === "limits" && root.pendingUpdateKind !== "force"))', "refresh priority")
        body = replace_once(body, "function providerEnabled(id) {",
                            'function providerEnabled(id) {\n    if (id === "copilot") return false', "provider filter")
        body = replace_once(body, "ready: record.ready === true || synced,",
                            'ready: record.ready === true || synced,\n      hubTopModel: String(record.hubTopModel || ""),',
                            "Hub model summary")
        body = replace_once(body, "  function refresh() { refreshAll(true) }",
                            '  property string activeUpdateKind: ""\n'
                            '  readonly property bool manualRefreshRunning: pendingUpdateKind === "force" ||\n'
                            '    (updateProcess.running && activeUpdateKind === "force")\n\n'
                            '  function refresh() { refreshAll(true) }', "refresh progress")
        body = replace_once(body, "    updateProcess.command = updateCommand(kind, agentIds)",
                            "    activeUpdateKind = kind\n    updateProcess.command = updateCommand(kind, agentIds)",
                            "active refresh kind")
    if name == "Panel.qml":
        # These packaged imports are relative to the original plugin, not its clone.
        for original, local, dependency in (
            ('import "../panels/elsewhen/Model.js" as Reorder',
             'import "upstream/Reorder.js" as Reorder', "elsewhen/Model.js"),
            ('import "../panels/tailscale" as Tailscale',
             'import "upstream" as Tailscale', "tailscale/TailscaleIcon.qml"),
        ):
            if original in body:
                body = replace_once(body, original, local, "panel dependency")
                filename = "Reorder.js" if dependency.endswith(".js") else Path(dependency).name
                imports[filename] = (source.parent / "panels" / dependency).read_text()
        body = replace_once(body, 'ipcTarget: "omarchy.agents"', 'ipcTarget: "ghoul.token-monitor-agents"', "IPC target")
        body = replace_once(body, 'moduleName: "omarchy.agents"',
                            'moduleName: "ghoul.token-monitor-agents"', "module name")
        body = replace_once(body, 'text: "󱚣"', 'text: "󰄨"', "bar icon")
        body = replace_once(body, 'Commons.I18n.t("agents.title")', '"Token Monitor"', "panel title")
        body = replace_once(body, "  function planLabel(p) {",
                            '  function planLabel(p) {\n'
                            '    if (p && p.providerId === "opencode" && p.tierLabel === "Usage only") {\n'
                            '      var tokens = Number(p.todayTotalTokens || 0)\n'
                            '      return Commons.I18n.tn("agents.tokensToday", tokens).arg(usage.formatTokenCount(tokens))\n'
                            '    }', "OpenCode usage label")
        body, count = re.subn(r"(?m)^  readonly property bool addButtonShown: [^\n]+$",
                              "  readonly property bool addButtonShown: false", body)
        if count != 1:
            raise SystemExit("Unrecognized Omarchy Agents header buttons")
        body = replace_once(body, "running: root.opened && root.summaryPhrases.length > 1 && root.indexShown",
                            "running: false", "rotating subtitle timer")
        body = replace_once(body, '    if (instructionsShown) hero.push({ kind: "instructions", index: 0 })',
                            '    hero.push({ kind: "refresh", index: 0 })', "refresh keyboard stop")
        body = replace_once(body, "    if (!target) refreshNow()",
                            '    if (!target || target.kind === "refresh") refreshNow()', "refresh keyboard action")
        body, count = re.subn(
            r"(?ms)^            trailingControl: Component \{\n.*?^            \}\n(?=^          \})",
            """            trailingControl: Component {
              HeroButton {
                id: refreshButton
                fontFamily: root.fontFamily
                hasCursor: root.hasKey("refresh")
                onHasCursorChanged: if (hasCursor) root.revealItem(refreshButton)
                onHovered: root.hoverAt("refresh")
                tooltip: usage.manualRefreshRunning ? "Refreshing quotas…" : "Reload quotas"
                onClicked: if (!usage.manualRefreshRunning) root.refreshNow()
                readonly property bool spinning: usage.manualRefreshRunning && Style.duration(850) > 0
                glyph: spinning ? "" : "󰑓"

                Canvas {
                  id: refreshSpinner
                  anchors.centerIn: parent
                  width: Style.space(16)
                  height: width
                  visible: refreshButton.spinning
                  readonly property color stroke: refreshButton.hot ? Commons.Color.accent : refreshButton.grey
                  onStrokeChanged: requestPaint()
                  onPaint: {
                    var ctx = getContext("2d")
                    ctx.reset()
                    ctx.strokeStyle = stroke
                    ctx.lineWidth = Style.space(2)
                    ctx.lineCap = "round"
                    ctx.beginPath()
                    ctx.arc(width / 2, height / 2, width / 2 - ctx.lineWidth, 0, Math.PI * 1.5)
                    ctx.stroke()
                  }

                  RotationAnimation on rotation {
                    from: 0
                    to: 360
                    duration: Style.duration(850)
                    loops: Animation.Infinite
                    running: refreshButton.spinning
                    onStopped: refreshSpinner.rotation = 0
                  }
                }
              }
            }
""", body)
        if count != 1:
            raise SystemExit("Unrecognized Omarchy Agents header controls")
        body = replace_once(body, "meta: root.heroPhrase", """meta: {
              var record = usage.enabledProviders.find(function(provider) { return !!provider.hubTopModel })
              if (!record || !record.hubTopModel) return ""
              var model = record.hubTopModel.replace(/[<>&]/g, "")
              return Commons.I18n.t("agents.mostlyModel").arg(model)
            }""", "header summary")
        body = replace_once(body, "        var line = []\n        if (removable(providers[p])",
                            '        var line = []\n        if (hubRow(providers[p])) {\n'
                            '          rows.push([{ kind: "provider", index: p }])\n'
                            '          continue\n        }\n        if (removable(providers[p])', "quota row keyboard stops")
        body = replace_once(body, "  function lineStop(p) {",
                            '  function hubRow(provider) {\n'
                            '    return provider && ["claude", "codex", "opencode"].indexOf(provider.providerId) >= 0\n  }\n\n'
                            '  function lineStop(p) {\n    if (hubRow(providers[p])) return "provider"', "Hub row focus")
        body = replace_once(body, "        id: sectionActions",
                            "        id: sectionActions\n        visible: !root.hubRow(section.provider)", "Hub row buttons")
        body = replace_once(body, "    readonly property bool alarming: window && window.percent >= 0.9",
                            '    readonly property real remaining: window ? root.clamp(1 - window.percent, 0, 1) : 0\n'
                            '    readonly property bool alarming: window && window.percent >= 0.9', "remaining quota")
        body = replace_once(body, "      if (percent >= 0) out.push(limitWindow(entry.label, percent, entry.resetsAt, entry.title))",
                            """      if (percent >= 0) {
        var window = limitWindow(entry.label, percent, entry.notStarted === true ? "" : entry.resetsAt, entry.title)
        window.windowMinutes = Number(entry.windowMinutes || 0)
        window.forecastAt = Number(entry.forecastAt || 0)
        window.forecastFreshUntil = Number(entry.forecastFreshUntil || 0)
        out.push(window)
      }""", "quota window duration")
        body = replace_once(body, '      value: compact.window ? compact.window.percent : -1\n'
                            '      alarming: compact.alarming\n      markers: compact.scoped',
                            '      value: compact.window ? compact.remaining : -1\n'
                            '      evenLeft: compact.evenLeft\n'
                            '      alarming: compact.alarming\n'
                            '      markers: compact.scoped.map(function(entry) { return { percent: 1 - entry.percent } })',
                            "remaining quota meter")
        body = replace_once(body, "    readonly property real resetMs: root.resetMsFor(window)",
                            """    readonly property real resetMs: root.resetMsFor(window)
    readonly property real evenLeft: {
      var duration = window ? window.windowMinutes * 60000 : 0
      return !stale && resetMs > 0 && resetMs <= duration ? resetMs / duration : -1
    }
    readonly property string forecastText: {
      if (stale || !window || !(window.forecastFreshUntil > root.nowMs && window.forecastAt > root.nowMs)) return ""
      var minutes = Math.ceil((window.forecastAt - root.nowMs) / 60000)
      var hours = Math.floor(minutes / 60)
      var rest = minutes % 60
      return "Runs out in " + (hours ? hours + "h" + (rest ? " " + rest + "m" : "") : rest + "m")
    }""", "even-use calculation and shared forecast")
        body = replace_once(body, "        if (compact.stale)\n", '        if (compact.forecastText) lines.push(compact.forecastText)\n'
                            "        if (compact.stale)\n", "forecast tooltip")
        body = replace_once(body, '      text: "00h 00m"\n', '      text: compact.forecastText || "00h 00m"\n', "forecast width")
        body = replace_once(body, '      text: compact.resetMs > 0 ? root.formatDuration(compact.resetMs) : ""',
                            '      text: compact.forecastText || (compact.resetMs > 0 ? root.formatDuration(compact.resetMs) : "")',
                            "forecast text")
        body = replace_once(body, "    property var markers: []",
                            "    property var markers: []\n    property real evenLeft: -1", "even-use marker input")
        body = replace_once(body, "    Repeater {\n      model: meter.markers",
                            """    Rectangle {
      visible: meter.evenLeft >= 0
      width: Style.space(4)
      height: meter.thickness * 2.5
      radius: width / 2
      anchors.verticalCenter: meterTrack.verticalCenter
      readonly property real offset: root.clamp(meterTrack.width * meter.evenLeft - width / 2, 0, meterTrack.width - width)
      x: LayoutMirroring.enabled ? meterTrack.width - width - offset : offset
      color: Commons.Color.accent
      border.width: 1
      border.color: root.surface
    }

    Repeater {
      model: meter.markers""", "even-use marker")
        # Account commands can invoke the collector; keep their output private too.
        account_path = json.dumps(f"PATH={target / 'bin'}:")
        body = replace_once(body, "  manageIpc: false", "  manageIpc: false\n"
                            f'  readonly property string accountPath: {account_path} + Quickshell.env("PATH")',
                            "account command path")
        for command in ("add", "rename", "use"):
            prefix = f'["omarchy-agent-account-{command}",'
            if prefix not in body:
                raise SystemExit(f"Unrecognized Omarchy Agents account command: {command}")
            body = body.replace(prefix, f'["env", root.accountPath, "omarchy-agent-account-{command}",')
        for command in ('&& omarchy-agent-usage-update --limits-only "$1"',
                        '&& { omarchy-agent-usage-update --force kimi || true; }'):
            if command in body:
                body = replace_once(body, command, command.replace(
                    "omarchy-agent-usage-update", '"$HOME/.local/bin/token-monitor-omarchy-update"'), "panel refresh")
        if "readonly property bool starterShown:" in body:
            body, count = re.subn(r'(?m)^  readonly property bool starterShown: [^\n]+$',
                                  '  readonly property bool starterShown: false', body)
            if count != 1:
                raise SystemExit("Unrecognized Omarchy Agents starter visibility")
        else:
            # Older panels have no shared visibility binding.
            for pattern in (
                r'^      if \(!blankSlate\) \{\n        var tiles = \[\]\n[^\n]*starterPrompts[^\n]*\n        rows.push\(tiles\)\n      \}\n',
                r'^  // A few ways into making Omarchy your own,.*?\n(?=  function renameAccount\b)',
                r'^    else if \(target.kind === "starter"\)[^\n]*\n',
                r'^          // ---------- Make something ----------\n.*?(?=^          Text \{)',
                r'^  // A starter: its glyph.*?(?=^  // The tinted square in the hero)',
            ):
                body = re.sub(pattern, "", body, flags=re.MULTILINE | re.DOTALL)
            if re.search(r'makeSomethingCool|starterPrompts|StarterTile|startPrompt|"starter"', body):
                raise SystemExit("Unrecognized Omarchy Agents starter section")
        # Hub account IDs are not Omarchy account registry IDs.
        actions = [("renameAccount", "p, account, label"), ("useAccount", "p, account")]
        if "function setSwitchMode" in body or "omarchy-agent-account-mode" in body:
            actions.append(("setSwitchMode", "p, mode"))
        for function, args in actions:
            signature = f"function {function}({args}) {{"
            body = replace_once(body, signature, signature +
                                '\n    if (p && ["claude", "codex", "opencode"].indexOf(p.providerId) >= 0) return', function)
        if '"run-line", line.providerId' in body:
            check = 'if (command[1] === "--agent" && line.account && !line.account.active)'
            body = replace_once(body, check, check[:-1] +
                                ' && ["claude", "codex", "opencode"].indexOf(line.providerId) < 0)', "launch account switch")
    executable = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("//"))
    if "omarchy-agent-usage-update" in executable:
        raise SystemExit(f"Unrecognized Omarchy Agents refresh path in {name}")
    files[name] = body

def save(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as file:
        file.write(text)
    os.replace(file.name, path)

state_dir = state / "token-monitor/agents"
(state_dir / "usage").mkdir(parents=True, exist_ok=True)
stock_order = state / "omarchy/agents/order.json"
order = state_dir / "order.json"
if stock_order.is_file() and not order.exists():
    save(order, stock_order.read_text())

bin_dir = target / "bin"
bin_dir.mkdir(parents=True, exist_ok=True)
shim = bin_dir / "omarchy-agent-usage-update"
if not shim.is_symlink() or shim.readlink() != helper:
    shim.symlink_to(helper)
assets = target / "assets"
if not assets.exists():
    assets.symlink_to(source / "assets", target_is_directory=True)
save(target / "collect-usage.sh", collector)
if imports:
    directory = target / "upstream"
    directory.mkdir(exist_ok=True)
    for name, body in imports.items():
        save(directory / name, body)
manifest["name"] = manifest["barWidget"]["displayName"] = "Token Monitor"
for name, body in files.items():
    save(target / name, body)
manifest["id"] = target.name
manifest["barWidget"]["aliases"] = []
save(target / "manifest.json", json.dumps(manifest, indent=2) + "\n")

PY
