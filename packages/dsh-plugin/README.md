# @leecoocie/dsh-wechat-ops

DeepSeek Harness (`dsh`) plugin for multi-account WeChat Official Account draft operations, bundling the zero-dependency `wechat-auto-ops-mcp` Python core.

- **Draft-only red line**: creates `newspic` / `news` drafts or exports local review bundles to `outbox/`. Never publishes or deletes drafts.
- **No plaintext secrets**: `cordis.patch.yml` never stores `AppSecret`, `access_token`, or image API keys. Keep credentials strictly in the `0600` local file (`wechat-ops set-secret`) or on your fixed-IP SSH bridge host.
- **Single source of truth**: bundles `src/wechat_ops_mcp/` directly inside the npm package. Zero `pip install` needed on user machines.
- **Context budget control**: splits all 33 tools into 4 toggleable groups (`core`, `guides`, `logs`, `ruleIteration`, all enabled by default and toggleable off to save context).

## Prerequisites

- Node.js `>= 20` (for running the plugin; check `@deepseek-ai/dsh` Node version requirement when launching the CLI)
- Python `>= 3.9` available as `python3` (or set `pythonPath` in plugin config)
- DeepSeek Harness `>= 0.4.0-rc.2`

## Install

```bash
dsh plugin --profile web add @leecoocie/dsh-wechat-ops
```

To uninstall cleanly:

```bash
dsh plugin --profile web remove @leecoocie/dsh-wechat-ops
```

## Configuration

All options are declared with `@deepseek-ai/schemastery` so DSH renders a native settings form automatically.

| Option | Default | Description |
| --- | --- | --- |
| `pythonPath` | `"python3"` | Path to Python `>= 3.9` executable |
| `opsHome` | `~/.wechat-ops-mcp` | Overrides `WECHAT_OPS_HOME` data directory |
| `account` | unset | Locks the session to a single `account_id` |
| `deliveryMode` | unset | Optional override: `local_export` / `direct` / `ssh_bridge` |
| `readonlyConfig` | `false` | Drops config/rule-mutation tools and sets `MCP_READONLY_CONFIG=1` |
| `toolPrefix` | `"wechat_ops_"` | Prefix added to every registered DSH tool name |
| `toolGroups.core` | `true` | 14 core onboarding, rules, drafting, image, and Outbox tools |
| `toolGroups.guides` | `true` | 6 profile, manual, source, shared skill, and de-AI-ification tools |
| `toolGroups.logs` | `true` | 8 daily/analysis/topic/pending log tools |
| `toolGroups.ruleIteration` | `true` | 5 rule update, diff learning, history, rollback, and audit tools |
| `enableGuidance` | `true` | Injects concise SOP and safety red lines when `@deepseek-ai/dsh-system-prompt` is loaded |
| `enableScheduleGuidance` | `true` | Adds scheduling tips for pairing with `@deepseek-ai/dsh-schedule` |
| `requestTimeoutMs` | `60000` | Per-tool MCP request timeout in milliseconds |
| `wechatApiBase` | unset | Optional WeChat API or custom reverse-proxy URL (no auth tokens) |
| `wechatProxyUrl` | unset | Optional static egress proxy URL for `direct` mode |
| `sshHost` / `sshUser` / `sshPort` / `sshKeyPath` | unset | Optional non-secret SSH bridge connection settings |

Example override in `~/.dsh/profiles/web/cordis.patch.yml` (remember DSH patches perform full-line `config` replacement, not deep merge):

```yaml
- id: wechat-ops
  name: '@leecoocie/dsh-wechat-ops'
  config:
    pythonPath: python3
    deliveryMode: local_export
    toolGroups:
      core: true
      guides: true
      logs: true
      ruleIteration: true
```

## Pairing with `@deepseek-ai/dsh-schedule`

This plugin intentionally reuses DSH's official scheduler (`@deepseek-ai/dsh-schedule`) instead of building a duplicate cron engine:

1. Ensure `@deepseek-ai/dsh-schedule` is enabled in your DSH profile.
2. Ask the agent to create a recurring task via `schedule_create` whose prompt calls `wechat_ops_get_run_instructions` for your `account_id`, drafts the post, pushes to drafts (or `local_export`), and reports the `media_id` or `outbox job_id`.
3. For 7x24 unattended execution, run DSH on an always-on machine or server (a sleeping laptop pauses scheduled triggers).

## Troubleshooting

- **`Failed to launch "python3"`**: install Python 3.9+ or set `pythonPath` to the absolute executable path.
- **WeChat error `40164` (IP not in whitelist)**: drafts are automatically saved in `~/.wechat-ops-mcp/outbox/`. Whitelist the exact IP printed in the error, then call `wechat_ops_retry_outbox` (or run `wechat-ops flush`).
- **Missing secrets in `direct` mode**: run `wechat-ops set-secret --account <account_id>` locally in your terminal (never paste `AppSecret` into chat).

## License

MIT
