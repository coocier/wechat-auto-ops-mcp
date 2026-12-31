# 实测宿主矩阵与统一 ImageRef 媒体通道

| 场景 | 是否全自动无人值守 | 是否需 HTTPS 域名 | 推荐出口 & 图片通道 | 实测关键边界 |
| --- | --- | --- | --- | --- |
| **1. Muse 云主机 + `L3_ssh_bridge`** | **是（推荐主力）** | **不需要** | SSH 公钥直连自有固定 IP 服务器 `remote-push`；Muse 本地磁盘路径直传 | Muse 产物在云端 VPS 且出口 IP 动态，**SSH 中转省不了**，但免域名/免 Nginx/`AppSecret` 不进 Muse |
| **2. Gemini 定时任务 + Google Drive / 图床 URL** | 条件支持 | **需要** | `L3_cloud_direct` + `gdrive://<FILE_ID>` / `drive.google.com` 链接 / 公网图床 `https://` | 复用 Gemini 会员免费生图额度；Drive 文件必须设为「知道链接可查看」 |
| **3. Gemini 定时任务 + 服务端 `generate_image`** | **是** | **需要** | `L3_cloud_direct` + `asset://` 短句柄 | 工程最稳、0 Base64，但消耗独立 API 额度（OpenAI 兼容 / Google AI Studio） |
| **4. Gemini Computer Use / 本地 Agent（Mac/PC）** | **仅半自动**（联网审批） | **不需要** | `--stdio` 或一行 CLI（`wechat-ops push-tietu --image /abs/path`） | Computer Use 联网命令必弹人工确认且依赖 Mac 在线、时间窗近似，**勿用于无人值守定时班次** |

## 无云服务器（L0–L3）

- **L0 (`local_export`)**：零服务器、零 AppSecret，产出 `outbox/.../DELIVERY.md` + 图片成品包。
- **L1 (`local_direct`)**：家宽直连，偶遇 `40164` 自动提取被拒 IP 并暂存 `pending_ip`，加白后 `wechat-ops flush` 补推不丢稿。
- **L2 (`proxy`)**：本机 + 静态出口代理，白名单固定不变。
- **L3 (`cloud_direct` / `relay`)**：固定 IP 云服务器 7×24 运行或挂 20 行无状态 `nginx-wx-relay.conf`。
