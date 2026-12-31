# 核心 MCP 服务契约参考

`wechat-ops-mcp` 是平台无关的纯 Python 3.9+ 标准库 **stdio MCP 服务**。不管你用什么 AI 工具，只要能挂载 stdio MCP，就能拿到完整的多公众号规则引擎、草稿箱读写与防丢稿 Outbox。

本仓库不在核心代码里做任何特定 AI 平台的适配，也不内置远程 HTTP/OAuth 服务。

## 安装与启动

```bash
git clone <YOUR_GITHUB_REPO_URL> wechat-auto-ops-mcp
cd wechat-auto-ops-mcp
pip install -e .

# 1. 生成脱敏配置模板与 0600 密钥占位模板
wechat-ops init

# 2. 按注释编辑 ~/.wechat-ops-mcp/wechat-ops.yaml 后校验应用
wechat-ops apply --offline

# 3. 启动 stdio MCP 服务（推荐加 --account 锁死单号，多号可省略）
wechat-ops serve --account <account_id>
# 或者使用独立入口（等价）
wechat-ops-mcp --account <account_id>
```

## 3 种出口模式（`global.delivery_mode`）

| 模式 | 适用场景 | 怎么处理微信 `40164` IP 白名单 | 微信密钥放哪里 |
| --- | --- | --- | --- |
| `local_export`（默认） | 开箱试跑、无服务器、不想填 `AppSecret` | 跳过微信接口，导出成品包和 30 秒核对卡到 `outbox/` | 无需填写 |
| `direct` | 直接调用微信 API（可配合可选 `wechat_proxy_url` 或自定义 `wechat_api_base`） | 遇 `40164` 自动解析被拒 IP 并暂存 `outbox/`，加白后跑 `wechat-ops flush` 幂等补推 | 当前机器 `0600` 文件 |
| `ssh_bridge` | AI 跑在动态 IP 云主机（如 Muse），用户另有固定 IP 服务器 | 经 SSH 管道调用远端 `wechat-ops remote-push`，从固定 IP 出口发微信 | 仅放在固定 IP 服务器 `0600` 文件 |

## 9 个核心 CLI 子命令

所有命令支持顶层参数 `--home <DIR>`（默认读取 `WECHAT_OPS_HOME` 或 `~/.wechat-ops-mcp`）。

```bash
wechat-ops init [--output <path>] [--force]                  # 生成配置模板与 0600 密钥模板（绝不覆盖已有 secrets）
wechat-ops apply [config_file] [--dry-run] [--offline]       # 一次校验并幂等应用 wechat-ops.yaml
wechat-ops set-secret --account <id> [--appid <id>]          # 隐藏输入写入 AppID/AppSecret（0600）
wechat-ops set-secret --image-provider <alias>               # 隐藏输入写入服务端生图 API Key（0600）
wechat-ops add-account <id> --name "名称" [--preset ...]      # 非交互式创建或更新单个公众号档案
wechat-ops serve [--account <id>] [--stdio]                  # 启动 stdio MCP 服务（--stdio 为兼容开关）
wechat-ops doctor [--offline] [--rules] [--account <id>]     # 5 项健康体检 + 可选规则膨胀审计
wechat-ops flush [--account <id>] [--job-id <id>]            # 幂等补推 pending_ip / failed Outbox 任务
wechat-ops remote-push                                       # 固定 IP 服务器 SSH 接收器（从 stdin 收 JSON）
wechat-ops rules show|history|audit|rollback <id>            # 查看生效规则、历史快照、膨胀审计与回滚
```

## MCP 工具清单（33 个）

### 全局与初始化（8 个）
- `list_accounts`：列出已配置公众号（0 账号冷启动返回 `unconfigured`）。
- `onboarding_status`：查看初始化状态、`delivery_mode`、凭证就绪情况与账号汇总。
- `list_domain_presets`：列出内置行业预设包（`tech-indie` / `lifestyle-travel` / `general`）。
- `get_shared_skill`：读取共享规范（`tietu_base` / `article_base` / `ops_methodology`）。
- `get_deai_skills`：读取去 AI 味规范（可按 `account_id` 过滤）。
- `generate_image`：服务端生图并返回短句柄 `asset://<id>`（支持 `openai_compat` 和 `gemini`）。
- `list_outbox`：查看本地 `outbox/` 任务（`exported` / `pending_ip` / `failed` / `pushed`）。
- `upsert_account_config`：幂等创建或更新账号配置（绝不覆盖 `logs/`，绝不接收 `AppSecret`）。

### 单号运营、推送与规则迭代（25 个）
- 档案与规则读取：`get_account_profile`、`get_effective_rules`、`get_operations_manual`、`get_tietu_skill`、`get_source_rules`、`get_run_instructions`
- 状态与日志：`get_status`、`get_daily_log`、`get_analysis_log`、`get_topic_pool`、`get_pending`、`append_daily_log`、`append_analysis_log`、`append_topic_pool`、`append_pending`
- 微信草稿箱与补推：`check_wechat`、`list_wechat_drafts`、`push_wechat_tietu`、`push_wechat_article`、`retry_outbox`
- 规则迭代与回滚：`apply_rule_update`、`learn_from_edit`、`list_rule_history`、`rollback_rule_update`、`audit_rules`

启动时传入 `--account <account_id>` 后，所有单号工具自动锁定到该账号，传入其他 `account_id` 会被硬拦截。

## MCP Resources 与 Prompts

- **Resources**：`ops://shared/skills/{tietu_base,article_base,ops_methodology}` 与 `ops://accounts/<account_id>/{profile.md,style_overrides.md,manual.md,sources.md,logs/*.md}`。
- **Prompts**：0 账号时暴露 `onboard:start`；有账号后按节奏暴露 `run:<account_id>` 或 `run:<account_id>:<shift>`。

## 统一图片引用 `ImageRef`

`push_wechat_tietu` 和 `push_wechat_article` 接受 4 种平台无关的图片引用：

1. `file://...` 或本地磁盘绝对路径（推荐，像素 0 字节经过模型上下文）。
2. `asset://<id>`：调用 `generate_image` 返回的短句柄（默认 TTL 24 小时）。需要在 `wechat-ops.yaml` 开启 `global.image_gen`，并通过 `wechat-ops set-secret --image-provider <别名>` 录入 API Key。支持两种适配器：
   - `openai_compat`：`POST {base_url}/images/generations`（兼容 `b64_json` 与 `url`）。
   - `gemini`：模型名以 `imagen-` 开头走 `:predict`，其余走 `:generateContent`。
3. `https://...`（或 `http://`）公网图片直链。
4. `base64`：兼容兜底；解码失败时会报错提示改用本地路径、`asset://` 或 `https://`。

## 数据目录与三层规则继承

所有可变数据默认存放在 `~/.wechat-ops-mcp/`，升级仓库代码不会覆盖配置、密钥和日志：

```text
~/.wechat-ops-mcp/
  wechat-ops.yaml             # 声明式主配置（不含密钥）
  config.json                 # apply 编译出的运行时全局配置
  secrets/mcp_accounts.json   # 0600 权限，微信 AppID/AppSecret 与生图 API Key
  ops/
    shared/overrides/         # 第 2 层：用户全局覆写（同名文件覆盖内置默认）
    accounts/<account_id>/    # 第 3 层：profile.md、style_overrides.md、manual.md、sources.md、logs/、.history/
  outbox/                     # local_export 成品包与 40164 暂存任务
  tmp_assets/                 # asset:// 临时图（默认 TTL 24 小时）
```

规则优先级从低到高：`内置默认层` → `全局覆写层` → `单号专属层（profile.md + style_overrides.md）`。

## 环境变量

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `WECHAT_OPS_HOME` | 用户数据根目录 | `~/.wechat-ops-mcp` |
| `WECHAT_OPS_DIR` | 覆盖策略目录 | `$WECHAT_OPS_HOME/ops` |
| `WECHAT_SECRETS_FILE` | 覆盖凭证文件路径 | `$WECHAT_OPS_HOME/secrets/mcp_accounts.json` |
| `WECHAT_DELIVERY_MODE` | 临时覆盖 `delivery_mode`（`local_export` / `direct` / `ssh_bridge`） | 读取 `config.json` |
| `WECHAT_API_BASE` | 微信接口或自定义反代地址 | `https://api.weixin.qq.com` |
| `WECHAT_PROXY_URL` | `direct` 模式下的静态出口代理地址 | 空 |
| `WECHAT_RELAY_TOKEN` | 自定义反代鉴权头 `X-Relay-Token` | 空 |
| `WECHAT_SSH_HOST` / `WECHAT_SSH_USER` / `WECHAT_SSH_PORT` / `WECHAT_SSH_KEY` | 覆盖 `ssh_bridge` 连接参数 | 读取 `config.json` |
| `MCP_READONLY_CONFIG` | 设为 `1` 锁定 `upsert_account_config`、`apply_rule_update`、`learn_from_edit(apply=True)`、`rollback_rule_update` | `0` |
