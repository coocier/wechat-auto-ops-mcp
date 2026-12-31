# Gemini 实战指南（定时任务与 Computer Use）

Gemini 有两种完全不同的使用方式，先按需求选对路径：

| 路径 | 能不能 7x24 无人值守 | 要不要公网 HTTPS 域名 | 推荐场景 |
| --- | --- | --- | --- |
| 路径 A：网页/手机端定时任务（纯云端沙盒） | 能（推荐） | 需要 | 有固定 IP 云服务器，希望自动按点跑草稿 |
| 路径 B：本机 Computer Use | 仅半自动 | 不需要 | 人坐在电脑前临时发起单次推稿 |

## 路径 A：Gemini 网页/手机端定时任务（远程 HTTPS MCP）

前置条件：
- 一台带固定公网 IP 的云服务器，已安装本仓库并绑好指向该服务器的域名（如 `https://mcp.your-domain.com`）。
- 已将服务器固定出口 IP 加入微信公众号「设置与开发 → 基本配置 → IP 白名单」。

### 第 1 步：配置模板并应用

在服务器编辑 `~/.wechat-ops-mcp/wechat-ops.yaml`：
- `global.infra_tier: L3_cloud_direct`
- `global.host_archetypes: [gemini]`
- `global.base_url: "https://mcp.your-domain.com"`（换成你的域名）
- 账号 `image_policy`：选 `server_generate`（最稳）或 `host_native`（配合 Google Drive / 公网图床）

执行：

```bash
wechat-ops set-secret --account <account_id>
wechat-ops apply
```

### 第 2 步：启动 HTTP 服务并配置 HTTPS 反代

启动服务（也可用 `docker compose up -d` 或 `deploy/wechat-ops-mcp.service.sample` 托管为系统服务）：

```bash
MCP_BASE_URL=https://mcp.your-domain.com \
  wechat-ops serve --host 127.0.0.1 --port 18787
```

反代配置样例见 `deploy/nginx-mcp.conf.sample` 和 `deploy/Caddyfile.sample`。如果使用 Nginx，务必保持：

```nginx
proxy_request_buffering off;
```

本服务端已内置完整的 `Transfer-Encoding: chunked` 解码，兼容 Gemini 自定义 MCP 连接器的流式请求体。

### 第 3 步：选择图片通道（避免 Base64 截断）

不要让 Gemini 把大图转成 Base64 塞进 MCP 参数，三选一：

1. **Google Drive 中转（复用 Gemini 会员额度）**：生图后上传至 Google Drive，将共享权限设为「知道链接的任何人可查看」，直接把分享链接或 `gdrive://<FILE_ID>` 传给推送工具。服务端会自动转为下载直链（若收到登录网页会报错提醒）。
2. **公网图床直链（复用 Gemini 会员额度）**：上传至公网图床后传 `https://...` 图片 URL。
3. **服务端 `generate_image` → `asset://`（工程最稳，消耗独立 API 额度）**：在 `wechat-ops.yaml` 开启 `global.image_gen`，并运行 `wechat-ops set-secret --image-provider <别名>` 录入 API Key。

### 第 4 步：在 Gemini 添加锁死单号端点

1. 在服务器上读取 OAuth 授权口令文件 `~/.wechat-ops-mcp/state/password.txt`。
2. 在 Gemini 自定义 MCP 连接器中填写**单号锁死端点**（防止多号误串）：
   - `https://mcp.your-domain.com/mcp/<account_id>`
3. 浏览器弹出授权页面时，输入 `password.txt` 中的口令完成 OAuth 2.1 连接。
4. 若需通过浏览器补录密钥，访问 `https://mcp.your-domain.com/setup/secrets`（同样需要授权口令）。

验收：

```bash
curl -s https://mcp.your-domain.com/health
```

应返回 `"ok": true` 以及包含 `<account_id>` 的 `"accounts"` 列表。

---

## 路径 B：Gemini Computer Use（本机半自动 CLI）

> 警告：实测表明 Gemini Computer Use 的联网命令会强制弹出人工审批，且依赖你的电脑保持在线不休眠、定时触发为近似时间窗。它只适合人在线时的半自动单次推稿，不要用于 7x24 无人值守定时任务。无人值守场景请选路径 A 或 [muse.md](muse.md)。

优势：不需要公网 HTTPS 域名、不需要 Nginx；图片直接传本机磁盘绝对路径，0 Base64 经过模型上下文。

### 第 1 步：本机配置

在 `wechat-ops.yaml` 中设置：
- `global.infra_tier: L1_local_direct`（无 AppSecret 则先用 `L0_local_export`）
- `global.host_archetypes: [computer_use]`
- 账号 `image_policy: local_file`

执行 `wechat-ops apply`，然后查看生成的命令手册：

```bash
cat ~/.wechat-ops-mcp/workflows/clients/computer-use-cli.md
```

### 第 2 步：让 Gemini 依次执行确定性 CLI

```bash
# 1. 拉齐执行指令、三层生效规则和防重复日志
wechat-ops context <account_id> --archetype computer_use

# 2. 只读检查连通性与草稿箱
wechat-ops check <account_id>
wechat-ops drafts <account_id>

# 3. 推送贴图草稿（直接传本机图片路径）
wechat-ops push-tietu <account_id> \
  --title "标题" \
  --content-file /abs/path/body.txt \
  --image /abs/path/cover.png

# 4. 推送长图文草稿（内嵌图占位符 {{img1}}..{{imgN}}）
wechat-ops push-article <account_id> \
  --title "标题" \
  --html-file /abs/path/article.html \
  --cover /abs/path/cover.jpg

# 5. 追加留痕日志 / 白名单变动加白后补推 Outbox
wechat-ops log <account_id> daily --text "已推标题 | media_id=..."
wechat-ops flush --account <account_id>
```
