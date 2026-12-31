# 双运行拓扑与统一 ImageRef 媒体通道

按**执行拓扑**而非厂商名区分：

| 拓扑 | 典型宿主 | 推荐调用与图片通道 | 是否需要公网 HTTPS 域名 |
| --- | --- | --- | --- |
| **拓扑 1：同机直连** | **Muse 云主机直装** | 直接发 GitHub 仓库在云主机内跑 `--stdio --account <id>`，原生生图 + 磁盘路径直传 | **不需要** |
| **拓扑 1：同机直连** | **Gemini + Computer Use（Mac/PC 本机授权）** | 本机 `--stdio` MCP 或一行确定性 CLI（`wechat-ops context / push-tietu / push-article / check / drafts / log`），直接传本机图片绝对路径 | **不需要** |
| **拓扑 1：同机直连** | **本地 Agent / IDE**（Claude Code / Antigravity / Cursor / Codex） | `--stdio --account <id>` + `file://` 本地路径直读（0 Base64） | **不需要** |
| **拓扑 2：纯云端隔离沙盒** | 未开 Computer Use 的 Gemini 网页/手机端定时任务、ChatGPT/Claude Web | 远程 `/mcp/<id>` + 服务端 `generate_image`（`asset://` 短句柄）；Nginx 需开 `proxy_request_buffering off` | **需要**（VPS 或临时 `cloudflared tunnel`） |

## 无云服务器（L0–L3）

- **L0 (`local_export`)**：零服务器、零 AppSecret，产出 `outbox/.../DELIVERY.md` + 图片成品包。
- **L1 (`local_direct`)**：家宽直连，偶遇 `40164` 自动提取被拒 IP 并暂存 `pending_ip`，加白后 `wechat-ops flush` 补推不丢稿。
- **L2 (`proxy`)**：本机 + 静态出口代理，白名单固定不变。
- **L3 (`cloud_direct` / `relay`)**：固定 IP 云服务器 7×24 运行或挂 20 行无状态 `nginx-wx-relay.conf`。
