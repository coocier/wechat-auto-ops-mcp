# CLI 命令、`ImageRef` 与环境变量参考

所有子命令均支持顶层参数 `--home <DIR>` 临时指定数据目录（默认读取 `WECHAT_OPS_HOME` 或 `~/.wechat-ops-mcp`）。

## 声明式配置与凭证管理

```bash
wechat-ops init                                          # 生成 wechat-ops.yaml 与 0600 密钥占位模板
wechat-ops init --output ./wechat-ops.yaml --force       # 指定路径并覆盖已有 yaml（绝不覆盖 secrets）
wechat-ops apply                                         # 校验并应用默认 $WECHAT_OPS_HOME/wechat-ops.yaml
wechat-ops apply ./my.yaml --dry-run                     # 只做校验和变更预览，不写入磁盘
wechat-ops apply ./my.yaml --offline                     # 跳过公网 IP 与微信 API 探测
wechat-ops set-secret --account <id>                     # 隐藏输入写入 AppID/AppSecret（0600）
wechat-ops set-secret --image-provider openai            # 隐藏输入写入生图 API Key（0600）
wechat-ops setup                                         # 兼容入口：等同 init（加 --config 则等同 apply）
```

## 单号管理、服务启动与工作流编译

```bash
wechat-ops add-account <id> --name "名称" --preset tech-indie --modes tietu,article --schedule shifts
wechat-ops serve --stdio --account <id>                  # stdio 模式（本地 Agent / Muse 云主机，允许本地图片路径）
wechat-ops serve --host 127.0.0.1 --port 18787           # HTTP + OAuth 2.1 模式
wechat-ops export-workflows --archetypes local_agent,muse,computer_use,gemini,cloud_remote
```

## 体检与 Outbox 防丢稿补推

```bash
wechat-ops doctor --rules                                # 全量体检 + 规则膨胀审计（可加 --offline / --account <id>）
wechat-ops flush                                         # 幂等补推所有 pending_ip / failed 任务
wechat-ops flush --account <id> --job-id <job_id>        # 只补推指定任务
```

## 确定性单行操作（本机终端 / Computer Use）

```bash
wechat-ops context <id> --archetype computer_use         # 一次拉齐执行指令、生效规则与最近日志
wechat-ops check <id>                                    # 只读检查微信草稿箱接口（draft/count）
wechat-ops drafts <id> --offset 0 --count 20             # 只读盘点草稿箱列表
wechat-ops push-tietu <id> --title "标题" --content-file body.txt --image /abs/cover.png
wechat-ops push-article <id> --title "标题" --html-file body.html --cover /abs/cover.jpg --image /abs/fig1.png
wechat-ops log <id> daily --text "已推标题 | media_id=..." # 可选：daily / analysis / topic_pool / pending
```

`push-tietu` 和 `push-article` 可加 `--export-only`，强制只导出本地成品包不调用微信接口。

## 规则查看、审计与回滚

```bash
wechat-ops rules show <id>                               # 查看三层合并后的生效规则
wechat-ops rules history <id>                            # 列出 .history/ 可回滚快照
wechat-ops rules rollback <id> --snapshot-id <snap_id>   # 恢复指定快照（省略则回滚最新一份）
wechat-ops rules audit <id>                              # 检查体积(>4KB)、条数(>25)、重复项与范例数(>3)
```

## 远端接收器（`L3_ssh_bridge` 内部调用）

```bash
wechat-ops remote-push                                   # 运行在固定 IP 服务器，从 stdin 收 JSON 直推微信
```

## 统一图片引用 `ImageRef` 与服务端生图

推送工具按宿主环境接受 4 种图片引用：

1. `asset://<id>`：调用服务端 `generate_image` 返回的短句柄（默认 TTL 24 小时），像素 0 字节经过大模型上下文。内置两种适配器：
   - `openai_compat`：兼容 OpenAI Images 及聚合中转端点（`POST {base_url}/images/generations`，兼容 `b64_json` 与 `url`）。
   - `gemini`：Google Gemini / Imagen REST API（模型名以 `imagen-` 开头走 `:predict`，其余生图模型走 `:generateContent`）。
2. `https://...` / `gdrive://<FILE_ID>`：公网图床直链或 Google Drive 分享链接（自动识别 `file/d/...`、`open?id=...`、`uc?id=...` 与 `gdrive://` 并转为下载直链）。
3. `file://...` 或绝对路径：仅在 `--stdio` 模式与本机 CLI 中启用，HTTP 模式硬拦截。
4. `base64`：兼容兜底；解码失败时报错提示云端沙盒改用 `gdrive://`、`https://` 或 `asset://`。

## 环境变量

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `WECHAT_OPS_HOME` | 用户数据根目录 | `~/.wechat-ops-mcp` |
| `WECHAT_OPS_DIR` | 覆盖策略目录 | `$WECHAT_OPS_HOME/ops` |
| `WECHAT_SECRETS_FILE` | 覆盖凭证文件路径 | `$WECHAT_OPS_HOME/secrets/mcp_accounts.json` |
| `MCP_STATE_DIR` | OAuth 状态与授权口令目录 | `$WECHAT_OPS_HOME/state` |
| `MCP_BASE_URL` | 远程 HTTP MCP 对外 HTTPS 地址 | `http://<HOST>:<PORT>` |
| `MCP_HOST` / `MCP_PORT` | HTTP 服务监听地址与端口 | `127.0.0.1` / `18787` |
| `MCP_READONLY_CONFIG` | 设为 `1` 锁定配置与规则修改工具 | `0` |
| `WECHAT_INFRA_TIER` | 临时覆盖部署档位 | 读取 `config.json` |
| `WECHAT_API_BASE` | 微信接口或 `relay` 中转地址 | `https://api.weixin.qq.com` |
| `WECHAT_PROXY_URL` | 静态出口代理地址（`L2_proxy` 用） | 空 |
| `WECHAT_RELAY_TOKEN` | `relay` 中转鉴权头 `X-Relay-Token` | 空 |
| `WECHAT_SSH_HOST` / `WECHAT_SSH_USER` / `WECHAT_SSH_PORT` / `WECHAT_SSH_KEY` | 覆盖 `L3_ssh_bridge` 连接参数 | 读取 `config.json` |
