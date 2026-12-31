# 避坑提醒与报错排错表

## 三个常见死坑

- 不要用 Cloudflare Workers 或 Vercel 做微信接口中转。它们的出网 IP 是动态池子，依然会触发 `40164`。
- 不要把 `AppSecret`、`access_token` 或生图 API Key 写进 `wechat-ops.yaml` 或发进大模型聊天窗口。
- 不要指望用「Gemini 定时任务 + Computer Use」跑 7x24 无人值守班次。联网审批弹窗会卡住最后一步推送，请改用 Muse + `L3_ssh_bridge` 或远程 HTTP MCP。

## 常见报错排错表

| 报错或现象 | 原因 | 解决方法 |
| --- | --- | --- |
| `安全拦截：配置项 ... 不能写入密钥字段` | 在 `wechat-ops.yaml` 中写了 `secret` / `api_key` 等敏感字段 | 从 yaml 中删掉该字段，改跑 `wechat-ops set-secret --account <id>` 或写入 `0600` 的 `secrets/mcp_accounts.json` |
| `检测到尚未替换的模板占位凭证` | `secrets/mcp_accounts.json` 仍保留 `wx_REPLACE_WITH_...` 占位符 | 运行 `wechat-ops set-secret --account <id>` 录入真实 `AppID` 和 `AppSecret` |
| `YAML 第 N 行不允许使用 Tab 缩进` | 配置文件缩进混入了 Tab 字符 | 把对应行开头的 Tab 换成 2 个空格，重新执行 `wechat-ops apply` |
| `errcode=40164`（白名单拦截） | 调用端公网出口 IP 不在微信公众号白名单内 | 从报错文案复制检测到的 IP，到微信后台「基本配置 → IP 白名单」追加保存，再运行 `wechat-ops flush` 补推 `outbox` |
| `Google Drive 返回了网页而非图片数据` | Drive 文件没有开启公开查看权限，下载到了登录页 | 在 Google Drive 将共享权限设为「知道链接的任何人可查看」，或改用公网图床直链 |
| `不是合法 Base64 或图片引用` | 纯云端沙盒把大图序列化成 Base64 时触发长度截断 | 改用 `gdrive://`、`https://` 图床直链，或开启服务端 `generate_image` 传 `asset://` |
| `安全拦截：在远程 HTTP 模式下禁止读取本地文件路径` | 通过远程 HTTP `/mcp` 传了 `file://` 或绝对路径 | 本机/Muse 云主机请改用 `--stdio` 或 CLI；纯云端请改用 `asset://`、`gdrive://` 或 `https://` |
| `当前服务处于只读配置模式（MCP_READONLY_CONFIG=1）` | 开启了配置与规则修改锁 | 确认需要修改规则时将 `MCP_READONLY_CONFIG` 改为 `0` 后重启服务 |
| 凭证文件权限提示过宽 | `mcp_accounts.json` 权限大于 `0600` | 运行 `chmod 600 ~/.wechat-ops-mcp/secrets/mcp_accounts.json` |
