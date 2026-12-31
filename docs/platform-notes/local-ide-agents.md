# 踩坑笔记：本地 IDE / Agent 工具（Cursor / Claude Code / Antigravity / OpenCode / Claude Desktop）

> 本文是纯实测经验记录。**本仓库不再维护各客户端的配置编译器或平台专属引导代码**，你可以直接拿核心 stdio MCP 按各家格式挂载。

## 怎么直接挂载核心 stdio MCP

核心服务是标准 JSON-RPC over stdio，无需公网 HTTPS 域名，图片可以直接传本机磁盘路径。按你所用客户端的 MCP 配置格式填入下面三要素即可：

- **command**：`python3`（或虚拟环境中的 Python 绝对路径）
- **args**：`["-m", "wechat_ops_mcp", "serve", "--account", "<account_id>"]`（多号去掉 `--account`）
- **env**：`{"WECHAT_OPS_HOME": "/absolute/path/to/.wechat-ops-mcp"}`（注意用绝对路径，不要留 `~`）

两个常见格式差异提醒：
- Cursor、Antigravity、Claude Desktop、Claude Code 的 `.mcp.json` 通常写在 `mcpServers` 下。
- OpenCode 的 `opencode.json` 结构不同，写在 `mcp` 下且需要 `"type": "local"`、`command` 为数组、环境变量字段名为 `environment`。

## 实测必踩的坑与瓶颈

1. **没有原生云端 7x24 调度**
   - 这些工具本质上是交互式开发/桌面助手，依赖本机开机在线，不适合作为无人值守的云端定时排班平台。
2. **家宽 / 办公宽带动态出口 IP 频繁撞微信 `40164`**
   - 直接用 `delivery_mode: direct` 从本机连微信接口时，运营商隔几天换一次公网 IP，推送就会被微信拒掉。
   - 核心服务在 `direct` 模式下已经自带兜底：撞 `40164` 会把稿件与图片自动暂存到 `~/.wechat-ops-mcp/outbox/` 并给出被拒 IP。你去微信后台加白后，运行 `wechat-ops flush` 就能补推，不丢稿也不重跑生图。
   - 如果不想隔三差五改白名单，可以在 `wechat-ops.yaml` 里选填 `global.wechat_proxy_url`（静态出口代理），或者把 `delivery_mode` 改成 `ssh_bridge` 借用固定 IP 云服务器出口。

## 结论与适用边界

本地 IDE/Agent 非常适合**人在电脑前交互式选题、改稿、调规则、试跑 `local_export`**，配合核心 stdio MCP 体验顺畅；如果需要 7x24 无人值守自动产草稿，建议迁到 [Muse 自动化流水线](../../pipelines/muse/README.md)。
