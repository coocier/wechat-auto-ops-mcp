# 常见排错表

## 三个常见死坑

- 不要用 Cloudflare Workers 或 Vercel 做微信接口中转。它们的出网 IP 是动态池子，依然会触发 `40164`。
- 不要把 `AppSecret`、`access_token` 或生图 API Key 写进 `wechat-ops.yaml` 或发进大模型对话。
- 升级后旧版 `wechat-ops.yaml` 如果还保留着 `infra_tier`、`host_archetypes` 或 `base_url`，`wechat-ops apply` 会直接报错提示迁移到 `delivery_mode`。

## 报错对照表

| 报错或现象 | 原因 | 解决方法 |
| --- | --- | --- |
| `global.infra_tier 已移除` | 沿用了 v1.0 多平台版配置模板 | 将 `infra_tier` 改为 `delivery_mode`（`local_export` / `direct` / `ssh_bridge`），并删掉 `host_archetypes` 与 `base_url` |
| `安全拦截：配置项 ... 不能写入密钥字段` | 在 `wechat-ops.yaml` 写入了 `secret` / `api_key` 等字段 | 删除该字段，改跑 `wechat-ops set-secret --account <id>`（或 `--image-provider <alias>`） |
| `检测到尚未替换的模板占位凭证` | `secrets/mcp_accounts.json` 仍是 `wx_REPLACE_WITH_...` 占位值 | 运行 `wechat-ops set-secret --account <id>` 录入真实 `AppID` 与 `AppSecret` |
| `YAML 第 N 行不允许使用 Tab 缩进` | 配置文件混入了 Tab 缩进 | 将该行开头的 Tab 换成 2 个空格后重跑 `wechat-ops apply` |
| `errcode=40164`（白名单拦截） | 调用端公网出口 IP 不在公众号 IP 白名单中 | 复制报错中的检测 IP 到公众号后台「基本配置 → IP 白名单」追加保存，再运行 `wechat-ops flush` 补推 `outbox` |
| `SSH 桥接执行失败` | Muse 云主机免密 SSH 未打通，或远端未装 `wechat-ops` | 在 Muse 执行 `ssh -p <port> <user>@<host> "wechat-ops --help"` 排查公钥、端口与远端 `PATH` |
| `不是合法 Base64 或图片引用` | 大图被转成 Base64 时遭截断 | 改传本地磁盘路径（`file://`）、`generate_image` 的 `asset://` 短句柄，或 `https://` 直链 |
| `当前服务处于只读配置模式（MCP_READONLY_CONFIG=1）` | 开启了配置与规则修改锁 | 确认要改规则时把 `MCP_READONLY_CONFIG` 改为 `0` 后重启 MCP 会话 |
| 凭证文件权限提示过宽 | `mcp_accounts.json` 权限大于 `0600` | 运行 `chmod 600 ~/.wechat-ops-mcp/secrets/mcp_accounts.json` |
