# 本地 AI Agent / IDE 实战指南

适用平台：Cursor、Antigravity、Claude Code、OpenCode、Claude Desktop。

特点：通过本地 `--stdio` 启动 MCP 服务。不需要公网 HTTPS 域名、不需要 Nginx、不需要反向代理；图片直接传本机磁盘路径，0 字节 Base64 经过大模型上下文。

## 前置条件

1. 已完成 `pip install -e .`。
2. 已填写 `~/.wechat-ops-mcp/wechat-ops.yaml`（`host_archetypes` 包含 `local_agent`），并执行 `wechat-ops apply --offline`。
3. 确认自动生成了以下两份包含你本机 Python 路径的配置文件：
   - `~/.wechat-ops-mcp/workflows/clients/claude-cursor-mcp.json`
   - `~/.wechat-ops-mcp/workflows/clients/opencode-mcp.json`

## 本机出口与微信白名单怎么选

微信公众平台要求调用接口的出口 IP 在白名单内，本地电脑按以下 4 档按需选择（在 `wechat-ops.yaml` 的 `global.infra_tier` 修改后重跑 `wechat-ops apply`）：

- `L0_local_export`：不想配 `AppSecret` 或没服务器。只把成品包和封面导出到 `~/.wechat-ops-mcp/outbox/`，手动贴进公众号后台。
- `L1_local_direct`：家用/办公宽带直连微信。宽带 IP 变化报 `40164` 时，稿件和图片自动暂存 `outbox/`，报错给出精确被拒 IP，去微信后台加白后运行 `wechat-ops flush` 补推。
- `L2_proxy`：本机配置 `wechat_proxy_url` 静态出口代理，白名单固定不变。
- `L3_relay`：在一台固定 IP 云服务器部署 `deploy/nginx-wx-relay.conf.sample`（约 20 行无状态反代，`access_log off`），本地配置 `wechat_api_base` 和 `relay_token`。

## 各客户端接入步骤

将下列配置中的 `<account_id>` 与 `/path/to/python3` 替换为你本机的实际值（推荐直接复制 `~/.wechat-ops-mcp/workflows/clients/` 下编译好的 JSON）。

### Cursor

打开 `~/.cursor/mcp.json`（或项目根目录 `.cursor/mcp.json`），合并 `~/.wechat-ops-mcp/workflows/clients/claude-cursor-mcp.json` 的内容：

```json
{
  "mcpServers": {
    "wechat-ops-<account_id>": {
      "command": "python3",
      "args": ["-m", "wechat_ops_mcp", "serve", "--stdio", "--account", "<account_id>"],
      "env": {
        "WECHAT_OPS_HOME": "~/.wechat-ops-mcp"
      }
    }
  }
}
```

保存后重启 Cursor，在 Settings → MCP 中确认 `wechat-ops-<account_id>` 显示绿色可用。

### Antigravity

打开 Antigravity 的 MCP 配置文件，合并 `~/.wechat-ops-mcp/workflows/clients/claude-cursor-mcp.json` 中的 `mcpServers` 条目（格式与 Cursor 完全一致）。若使用绝对路径指定 `WECHAT_OPS_HOME`，请不要保留波浪号 `~`，使用完整目录路径如 `/Users/你的用户名/.wechat-ops-mcp`（编译产物已自动展开为绝对路径）。

### Claude Code

方式 A：直接用命令行添加（推荐）：

```bash
claude mcp add wechat-ops-<account_id> \
  -e WECHAT_OPS_HOME=$HOME/.wechat-ops-mcp \
  -- python3 -m wechat_ops_mcp serve --stdio --account <account_id>
```

方式 B：写入项目根目录 `.mcp.json`，内容与上面 Cursor 片段一致。

### OpenCode

OpenCode 使用 `opencode.json` 的 `mcp` 对象和 `"type": "local"` 结构（注意与 Cursor 的 `mcpServers` 不同）。直接合并 `~/.wechat-ops-mcp/workflows/clients/opencode-mcp.json` 到全局 `~/.config/opencode/opencode.json` 或项目根目录 `opencode.json`：

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "wechat-ops-<account_id>": {
      "type": "local",
      "command": ["python3", "-m", "wechat_ops_mcp", "serve", "--stdio", "--account", "<account_id>"],
      "enabled": true,
      "environment": {
        "WECHAT_OPS_HOME": "/absolute/path/to/.wechat-ops-mcp"
      }
    }
  }
}
```

### Claude Desktop

打开配置文件：
- macOS：`~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows：`%APPDATA%\Claude\claude_desktop_config.json`

合并 `~/.wechat-ops-mcp/workflows/clients/claude-cursor-mcp.json` 中的 `mcpServers` 节点，保存后完全退出并重开 Claude Desktop。

## 首次联调验收

1. 终端先跑一次离线或联网体检：

```bash
wechat-ops doctor --rules
```

2. 在 AI 助手里发送以下测试指令（只读，不发稿）：

```text
请调用 `get_status` 和 `get_effective_rules`，告诉我当前绑定的公众号名称、infra_tier、image_policy 和最近一条防重复日志。
```

3. 确认工具返回与你的 `wechat-ops.yaml` 一致后，即可参考 [../prompts.md](../prompts.md) 开始日常运营。
