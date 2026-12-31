# 其他未列出的 AI Agent 通用接入指南

如果你用的工具（如 Windsurf、Cline、Roo Code、Codex CLI、Cherry Studio、ChatGPT、Claude Web、n8n 或自研 Agent）没有出现在前几份指南里，不需要等专属教程。先判断它支持哪种调用能力，再对照下面三选一接入：

| 你的 AI 工具支持什么 | 选用模式 | 是否需要公网 HTTPS | 图片怎么传 |
| --- | --- | --- | --- |
| 本地 Stdio MCP（可启动本地进程） | 模式 1：Stdio MCP | 不需要 | 本机路径或 `file://` |
| 远程 HTTP MCP + OAuth 2.1（如网页版 AI） | 模式 2：Streamable HTTP MCP | 需要 | `gdrive://`、`https://` 或 `asset://` |
| 仅能执行终端命令（Shell Tool） | 模式 3：确定性 CLI | 不需要 | `--image /abs/path` |

## 模式 1：支持本地 Stdio MCP

大多数本地桌面客户端和 IDE 插件都兼容标准 JSON-RPC over stdio 协议。先在本机完成 `wechat-ops init`、编辑 `wechat-ops.yaml` 并执行 `wechat-ops apply --offline`，然后填入下面三项启动参数：

- **Command**：`python3`（或你虚拟环境的 Python 绝对路径，可直接从 `~/.wechat-ops-mcp/workflows/clients/claude-cursor-mcp.json` 复制）
- **Args**：`["-m", "wechat_ops_mcp", "serve", "--stdio", "--account", "<account_id>"]`
- **Env**：`{"WECHAT_OPS_HOME": "/absolute/path/to/.wechat-ops-mcp"}`

提示：去掉 `--account <account_id>` 参数会挂载为多号模式，调用账号工具时必须显式传 `account_id`。

## 模式 2：支持远程 Streamable HTTP MCP

适用纯云端 AI 平台（如 ChatGPT 自定义连接器、Claude Web Integrations 等）。

1. 按 [gemini.md](gemini.md) 的「路径 A」第 1 到第 2 步，在固定 IP 云服务器启动 HTTP MCP 并配置公网 HTTPS 反代（Nginx 保留 `proxy_request_buffering off;`）。
2. 在你的 AI 平台填写端点：
   - 单号锁死端点（推荐）：`https://<你的域名>/mcp/<account_id>`
   - 多号总入口：`https://<你的域名>/mcp`
3. OAuth 2.1 自动发现端点：
   - Authorization Server Metadata：`/.well-known/oauth-authorization-server`
   - Protected Resource Metadata：`/.well-known/oauth-protected-resource/mcp/<account_id>`
   - 授权口令位于服务器 `~/.wechat-ops-mcp/state/password.txt`
4. 传图约束：远程 HTTP 模式会硬拦截 `file://` 和本地磁盘路径。请改用 `gdrive://<FILE_ID>`、公网图床 `https://...` 或启用服务端 `generate_image`（`asset://`）。

## 模式 3：仅支持执行终端命令（CLI 契约）

如果工具不支持 MCP 协议，只要能运行 shell 命令即可完成全部运营动作：

```bash
wechat-ops context <account_id> --archetype local_agent
wechat-ops check <account_id>
wechat-ops drafts <account_id>
wechat-ops push-tietu <account_id> --title "标题" --content-file body.txt --image /abs/cover.png
wechat-ops push-article <account_id> --title "标题" --html-file body.html --cover /abs/cover.jpg
wechat-ops log <account_id> daily --text "已推标题 | media_id=..."
wechat-ops flush --account <account_id>
```

## 通用 3 步验收清单

无论你用哪种平台，接通后按下面 3 步确认即可开工：

1. 运行 `wechat-ops doctor --rules`（离线环境加 `--offline`），确认末尾为 `结论：检查通过`。
2. 让 AI 只读调用 `get_status`（或执行 `wechat-ops context <account_id>`），确认返回的 `account_id`、名称和 `image_policy` 正确。
3. 先跑一篇 `L0_local_export` 或 `--export-only` 试推，检查 `~/.wechat-ops-mcp/outbox/` 中的成品包后再切到正式推送微信草稿箱。
