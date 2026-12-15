# Token Monitor headless agent

Run these commands from the Supplement repository root:

```bash
install -d -m 700 ~/.config/token-monitor
printf '%s\n' 'https://your-hub.example' > ~/.config/token-monitor/hub-url
./scripts/configs/install-token-monitor.sh
./scripts/configs/set-token-monitor-secret.sh
systemctl --user enable --now token-monitor.service
```

The Hub HTTPS origin is local configuration, not a credential. The agent can
also accept `TOKEN_MONITOR_HUB_URL`. Use the Hub's existing shared secret at
the installer prompt. The script doesn't echo
the secret or overwrite an existing file. It saves the secret with mode `0600`
at `~/.config/token-monitor/hub.secret`, which systemd loads as a service
credential. Don't put the secret in chat, shell arguments, or the repository.
To rotate it, edit that file locally, keep its permissions, and restart the
service.

`scripts/setup.sh` also installs the agent using mise-managed Node and npm.
`--dry-run` previews the agent install without writing files or contacting
upstream; `--no-pkg` deploys the Stow links but skips the agent download and
dependency install.

The [headless agent](https://github.com/Javis603/token-monitor/blob/main/docs/headless-agent.md)
sends usage to your configured Hub.
It tracks Claude Code, Codex, OpenCode, and Hermes usage and archives their
history. Scheduled quota refresh is every fifteen minutes for Claude Code and every two
minutes for Codex, using their local sign-ins. OpenCode and Hermes are tracked
for usage only.

The launcher opts in to session titles. Set `TOKEN_MONITOR_SYNC_SESSION_TITLES=true`
on the **Hub** Worker to permit title sync. The agent negotiates permission
before sending titles. Set `TOKEN_MONITOR_SYNC_SESSION_TITLES=false` on the
agent to opt out. Titles can contain text derived from the first prompt.

Before upload, the agent matches OpenCode Claude Agent requests to local
Claude transcripts by time and input/cache counters. A complete match uses
the recorded Claude model ID under OpenCode and removes a second copy only
when the Claude session was counted too. Unmatched aliases stay separate.
LazyCommit is identified from the Claude SDK CLI entrypoint and commit prompt
signature, regardless of model. The matching inputs stay local. Removing the
source logs can prevent attribution on later scans; the archive stays original.

Claude and Codex quota checks share a private persisted cache and respect rate
limit cooldowns. Herdr and Omarchy show the companion Worker's Quota view (see
below); they never read the Hub. Opening the managed Omarchy Agents panel or
pressing Herdr's refresh button asks the agent for a fresh limits-only reading,
at most once every 15 seconds for Claude and Codex, then asks the Worker for a
fresh view. For the
OpenCode row, Omarchy scans local transcripts for OpenCode-hosted models;
the Hub's OpenCode client total also includes other providers used in that
client.
Manage these providers' sign-ins in their CLIs, not via Omarchy's quota rows.

An exhausted account with a confirmed zero reset-credit balance reuses its
last quota reading until the blocking windows reset. Codex checks credits
alone every two minutes while blocked with credits, and checks quota after a
likely redemption. Claude reports credits with its usage, so it keeps polling
if credit availability is unknown or credits remain. The panel shows known
banked resets beside the quota meters.

The device ID defaults to the hostname. If hostnames collide, set a unique
`TOKEN_MONITOR_DEVICE_ID` in a `systemctl --user edit token-monitor.service`
drop-in and keep it stable. The agent uses the existing upstream Linux state
directory (`${XDG_CONFIG_HOME:-$HOME/.config}/Token Monitor`). Keep that directory
to preserve history and stop any previous collector scanning the same usage
before starting this one.

## Service management

```bash
~/.local/bin/token-monitor-agent --dry-run       # Preview usage without uploading
systemctl --user status token-monitor.service
journalctl --user -u token-monitor.service -f
systemctl --user restart token-monitor.service
systemctl --user disable --now token-monitor.service  # Stop without deleting history
```

## Companion Worker

Put the deployed companion's HTTPS origin in
`${XDG_CONFIG_HOME:-$HOME/.config}/token-monitor/companion-url`. Put its
`AGENT_TOKEN` in `companion-agent-token` and its `WIDGET_TOKEN` in
`companion-read-token` beside it, both with mode `0600`. Restart the agent to
read the new settings. Keep the existing Hub credential unchanged.

Herdr and Omarchy apply no quota rules of their own. They render the Worker's
`GET /api/view`, which already decides which meters count, when readings are
stale and which run-out forecasts apply. If the Worker is unreachable they show
the last view they received, which goes stale on its own.

After successful Hub ingest the agent wakes the Worker when quota observations
change. The agent also checks the Worker's phone refresh queue every 30 seconds.
The queue check does not query providers. A pending request uses the same
limits-only Unix socket as the desktop clients and observes provider cooldowns.
The laptop can be behind NAT; no inbound listener is required.

### Provider event investigation

- Codex CLI 0.174.0's generated App Server schema includes
  `account/rateLimits/updated`. Its sparse payload is available on a connected
  App Server's event stream; an independently started server is not a
  documented subscription to existing CLI sessions. The agent still uses its
  existing provider path and fallback read.
- Claude Code 2.1.337 and the [status-line contract](https://code.claude.com/docs/en/statusline)
  expose optional quota percentages and reset times, without an observation
  timestamp. A redraw cannot safely replace a known provider observation.
- OpenCode 2.4.5 contains `session.usage.updated` and the experimental usage
  limits read. The [v2 API](https://opencode.ai/docs/api) distinguishes the
  session usage stream from subscription-quota readings. No extra
  provider checks are triggered by session events.

## Updates

Fresh installs use a tested upstream revision; rerunning setup leaves the
installed revision alone and rebuilds it if any patch changes:

```bash
./scripts/configs/install-token-monitor.sh --check-update
./scripts/configs/install-token-monitor.sh --update
./scripts/configs/install-token-monitor.sh --rollback
```

Updates prepare a new checkout and verify its pinned scanner before switching
`${XDG_DATA_HOME:-$HOME/.local/share}/supplement/token-monitor/current`.
Failed preparation leaves the running release in place, and a failed restart
restores the prior release. Rollback switches to the previous prepared checkout
and restarts the service if it was running. Credentials and usage history live
outside release directories and remain in place.
