# 三类宿主原型与统一 ImageRef 媒体通道

| 原型 | 典型宿主 | 推荐图片通道 | 是否需要公网 HTTPS 域名 & 说明 |
| --- | --- | --- | --- |
| A：云主机托管个人助理 | Muse | `host_native`（`--stdio` 直传云主机磁盘路径）或 `https://` | **不需要 HTTPS 域名**：自带云主机，直接把 GitHub 仓库发给它执行 `--stdio --account <id>` 本地安装运行；若云主机出口 IP 触发 `40164`，按需配 L1 Outbox / L2 静态代理 / L3 无状态 relay |
| B：纯云端隔离沙盒 | Gemini 定时任务、ChatGPT/Claude Web | `server_generate`（`asset://`） | **需要公网 HTTPS 域名**（独立 VPS 或临时 `cloudflared tunnel`）：调 MCP `generate_image` 返回短句柄 `asset://<id>`，像素 0 字节经过大模型上下文；Nginx 需开 `proxy_request_buffering off` |
| C：本地 Agent / IDE | Claude Code、Antigravity、Cursor、Codex | `local_file`（仅 `--stdio`） | **不需要 HTTPS 域名**：直接传本地磁盘绝对路径或 `file:///...`；远程 HTTP 模式硬禁用以防路径穿越 |

## 无云服务器（L0–L3）

- **L0 (`local_export`)**：零服务器、零 AppSecret，产出 `outbox/.../DELIVERY.md` + 图片成品包。
- **L1 (`local_direct`)**：家宽直连，偶遇 `40164` 自动提取被拒 IP 并暂存 `pending_ip`，加白后 `wechat-ops flush` 补推不丢稿。
- **L2 (`proxy`)**：本机 + 静态出口代理，白名单固定不变。
- **L3 (`cloud_direct` / `relay`)**：固定 IP 云服务器 7×24 运行或挂 20 行无状态 `nginx-wx-relay.conf`。
