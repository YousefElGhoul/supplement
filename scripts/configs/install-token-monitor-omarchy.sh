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
    if name == "Panel.qml":
        body = replace_once(body, 'ipcTarget: "omarchy.agents"', 'ipcTarget: "ghoul.token-monitor-agents"', "IPC target")
        body = replace_once(body, 'moduleName: "omarchy.agents"',
                            'moduleName: "ghoul.token-monitor-agents"', "module name")
        body = replace_once(body, 'text: "󱚣"', 'text: "󰄨"', "bar icon")
        body = replace_once(body, 'Commons.I18n.t("agents.title")', '"Token Monitor"', "panel title")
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
manifest["name"] = manifest["barWidget"]["displayName"] = "Token Monitor"
for name, body in files.items():
    save(target / name, body)
manifest["id"] = target.name
manifest["barWidget"]["aliases"] = []
save(target / "manifest.json", json.dumps(manifest, indent=2) + "\n")

PY
