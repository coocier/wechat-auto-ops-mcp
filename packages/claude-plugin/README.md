# Claude Code Plugin: `wechat-auto-ops`

Zero-duplication Claude Code plugin wrapping the PyPI package [`wechat-auto-ops-mcp`](https://pypi.org/project/wechat-auto-ops-mcp/) via `uvx wechat-auto-ops-mcp serve`.

## Prerequisites

- Python `>= 3.9`
- [`uv`](https://docs.astral.sh/uv/) (`uvx` available on `PATH`)
- Claude Code with `/plugin` support

## Install

```text
/plugin marketplace add coocier/wechat-auto-ops-mcp
/plugin install wechat-auto-ops@wechat-auto-ops
```

## Credential Setup (Never Paste Secrets Into Chat)

The plugin defaults to `local_export` mode (safe offline preview bundles in `~/.wechat-ops-mcp/outbox/`).

When using `direct` mode to push WeChat drafts from this machine:

```bash
uvx wechat-auto-ops-mcp init
uvx wechat-auto-ops-mcp apply --offline
uvx wechat-auto-ops-mcp set-secret --account <account_id>
```

## Included Components

- **`.mcp.json`**: mounts the stdio MCP server using `uvx wechat-auto-ops-mcp serve` (all 33 tools dynamically synced from PyPI releases).
- **`skills/wechat-auto-ops/SKILL.md`**: entry routing, Outbox `40164` recovery, and draft-only / zero-secret safety red lines.

## Safety Red Lines

- Draft-only (`newspic` / `news`) or local export bundles. Never publishes or deletes drafts.
- Secrets stay strictly in `~/.wechat-ops-mcp/secrets/mcp_accounts.json` (`0600`) or on your fixed-IP SSH bridge host.

## License

MIT
