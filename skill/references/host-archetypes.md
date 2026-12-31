# 三类宿主原型与统一 ImageRef 媒体通道

| 原型 | 典型宿主 | 推荐图片通道 | 说明 |
| --- | --- | --- | --- |
| A：托管型个人助理 | Muse、云端托管助理 | `host_native` 或 `https://` | 远程锁死端点 `/mcp/<account_id>`，支持直链与大载荷透传 |
| B：纯云端隔离沙盒 | Gemini 定时任务、ChatGPT/Claude Web | `server_generate`（`asset://`） | 调 MCP `generate_image` 返回短句柄 `asset://<id>`，像素 0 字节经过大模型上下文；Nginx 需开 `proxy_request_buffering off` |
| C：本地 Agent / IDE | Claude Code、Antigravity、Cursor、Codex | `local_file`（仅 `--stdio`） | 直接传本地磁盘绝对路径或 `file:///...`；远程 HTTP 模式硬禁用以防路径穿越 |

## 无云服务器（L0–L3）

- **L0 (`local_export`)**：零服务器、零 AppSecret，产出 `outbox/.../DELIVERY.md` + 图片成品包。
- **L1 (`local_direct`)**：家宽直连，偶遇 `40164` 自动提取被拒 IP 并暂存 `pending_ip`，加白后 `wechat-ops flush` 补推不丢稿。
- **L2 (`proxy`)**：本机 + 静态出口代理，白名单固定不变。
- **L3 (`cloud_direct` / `relay`)**：固定 IP 云服务器 7×24 运行或挂 20 行无状态 `nginx-wx-relay.conf`。
