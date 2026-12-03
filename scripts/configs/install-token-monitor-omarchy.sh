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
display_name = "Token Monitor"

state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
state_expr = "${XDG_STATE_HOME:-$HOME/.local/state}"
collector = Path("/usr/bin/omarchy-agent-usage-update").read_text()
stock_output = f'USAGE_DIR="{state_expr}/omarchy/agents/usage"'
if collector.splitlines().count(stock_output) != 1:
    raise SystemExit("Unrecognized Omarchy Agents collector output path")
collector = collector.replace(stock_output, f'USAGE_DIR="{state_expr}/token-monitor/agents/usage"')
# The native autoswitch command reads the stock usage files and updates the
# shared account registry. Leave automatic switching to the stock updater.
collector, count = re.subn(r"^# Fresh limits are when switching accounts.*?(?=^exit \$status$)",
                           "", collector, flags=re.MULTILINE | re.DOTALL)
if count != 1:
    raise SystemExit("Unrecognized Omarchy Agents autoswitch block")

helper = Path.home() / ".local/bin/token-monitor-omarchy-update"
files = {}
for name in ("Main.qml", "Panel.qml", "Agent.qml"):
    body = (source / name).read_text()
    if name in ("Main.qml", "Panel.qml"):
        if body.count("omarchy-agent-usage-update") != (2 if name == "Main.qml" else 1):
            raise SystemExit(f"Unrecognized Omarchy Agents refresh paths in {name}")
        if name == "Main.qml":
            for file_name in ("usage", "order.json"):
                if body.count(f'"/omarchy/agents/{file_name}"') != 1:
                    raise SystemExit(f"Unrecognized Omarchy Agents panel path: {file_name}")
                body = body.replace(f'"/omarchy/agents/{file_name}"', f'"/token-monitor/agents/{file_name}"')
            body = body.replace('"omarchy-agent-usage-update"', json.dumps(str(helper)))
            timer = 'onTriggered: root.runUpdate(root.nearLimit ? "limits" : "normal")'
            if timer not in body:
                raise SystemExit("Unrecognized Omarchy Agents refresh timer")
            body = body.replace(timer, timer.replace('"limits"', '"cached-limits"'))
            body = body.replace('if (kind === "limits") command.push("--limits-only")',
                                'if (kind === "limits" || kind === "cached-limits") command.push("--limits-only")\n'
                                '    if (kind === "cached-limits") command.push("--hub-only")')
            body = body.replace('if (kind === "force" || root.pendingUpdateKind === "")',
                                'if (kind === "force" || root.pendingUpdateKind === "" ||\n'
                                '          (kind === "limits" && root.pendingUpdateKind !== "force"))')
        else:
            body = body.replace("&& omarchy-agent-usage-update", '&& "$HOME/.local/bin/token-monitor-omarchy-update"')
    if name == "Panel.qml":
        for property_name in ("ipcTarget", "moduleName"):
            body = body.replace(f'{property_name}: "omarchy.agents"', f'{property_name}: "{target.name}"')
        if body.count('text: "󱚣"') != 1:
            raise SystemExit("Unrecognized Omarchy Agents bar icon")
        body = body.replace('text: "󱚣"', 'text: "󰄨"')
        stock_title = 'title: Commons.I18n.t("agents.title")'
        if body.count(stock_title) != 1:
            raise SystemExit("Unrecognized Omarchy Agents panel heading")
        body = body.replace(stock_title, f"title: {json.dumps(display_name)}")
        # Account commands can launch the updater themselves. Scope the
        # override to those commands so the stock panel still uses stock data.
        account_path = json.dumps(f"PATH={target / 'bin'}:")
        body = body.replace("  manageIpc: false", "  manageIpc: false\n"
                            f'  readonly property string accountPath: {account_path} + Quickshell.env("PATH")')
        for command, count in (("add", 3), ("rename", 1), ("use", 1)):
            prefix = f'["omarchy-agent-account-{command}",'
            if body.count(prefix) != count:
                raise SystemExit(f"Unrecognized Omarchy Agents account command: {command}")
            body = body.replace(prefix, f'["env", root.accountPath, "omarchy-agent-account-{command}",')
        # Remove the starter section, including its separator and keyboard stops.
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
        body = body.replace(
            "  // header, its Sign-in required link or switchable accounts, and the starter\n"
            "  // tiles, or the agents to add while picking one. Up and down change rows, left and right move along one.",
            "  // header and its sign-in or account controls, or the agents to add while picking one.\n"
            "  // Up and down change rows; left and right move along one.",
        )
        # Hub account IDs are not Omarchy account registry IDs.
        for function, args in (("renameAccount", "p, account, label"),
                               ("useAccount", "p, account"), ("setSwitchMode", "p, mode")):
            signature = f"function {function}({args}) {{"
            if signature not in body:
                raise SystemExit(f"Unrecognized Omarchy account action: {function}")
            body = body.replace(signature, signature + '\n    if (p && (p.providerId === "claude" || p.providerId === "codex")) return')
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

target.mkdir(parents=True, exist_ok=True)
bin_dir = target / "bin"
bin_dir.mkdir(exist_ok=True)
shim = bin_dir / "omarchy-agent-usage-update"
if not shim.is_symlink() or shim.readlink() != helper:
    shim.symlink_to(helper)
assets = target / "assets"
if not assets.exists():
    assets.symlink_to(source / "assets", target_is_directory=True)
save(target / "collect-usage.sh", collector)
for name, body in files.items():
    save(target / name, body)
manifest["id"] = target.name
manifest["name"] = display_name
manifest["barWidget"]["displayName"] = display_name
manifest["barWidget"]["aliases"] = []
save(target / "manifest.json", json.dumps(manifest, indent=2) + "\n")
PY
