# wechat-auto-ops-mcp

纯 Python 3.9+ 标准库实现（零第三方强制依赖）的多公众号运营与草稿箱 MCP 服务。自带多号文件夹隔离、0 账号交互式建档、封面与推文实战方法论、四道去 AI 味规范、统一图片引用层以及可回滚的规则覆写机制。

两条硬红线：
- 只建草稿（贴图 `newspic` / 长图文 `news`）或导出本地成品包，绝不自动发表，绝不删除草稿。
- 绝不在 AI 对话框里传递微信 `AppSecret` 或生图 API Key；密钥只保存在权限 `0600` 的本地文件中。

## 5 秒先选路：你的环境和平台怎么配

不要先急着装服务，先看自己落在哪一格：

| 场景 | 能不能 7x24 无人值守 | 要不要公网 HTTPS 域名 | 怎么解决微信 IP 白名单和传图 | 实测结论与注意事项 |
| --- | --- | --- | --- | --- |
| **1. Muse 云主机 + `L3_ssh_bridge`** | 能（推荐主力） | 不需要 | Muse 出口 IP 动态不固定，需将 Muse SSH 公钥加到你的固定 IP 云服务器，由 SSH 管道直传 `wechat-ops remote-push` | 产物在 Muse 云主机磁盘，免域名、免 Nginx、免 Base64，`AppSecret` 不进 Muse |
| **2. Gemini 定时任务 + Google Drive / 图床 URL** | 条件支持 | 需要 | `L3_cloud_direct` + `gdrive://<FILE_ID>` / `drive.google.com` 分享链接 / 公网图床 `https://` | 复用 Gemini 会员每日生图额度；Drive 文件必须开启「知道链接的任何人可查看」 |
| **3. Gemini 定时任务 + 服务端 `generate_image`** | 能 | 需要 | `L3_cloud_direct` + 服务端返回 `asset://` 短句柄 | 工程最稳、0 Base64，但消耗独立的 OpenAI 兼容或 Google AI Studio API 额度 |
| **4. Gemini Computer Use / 本地 Agent（Mac/PC）** | 仅半自动 | 不需要 | `--stdio` 或一行 CLI（`wechat-ops push-tietu --image /abs/path`） | Computer Use 联网命令必弹人工审批，且依赖电脑在线、时间窗近似，勿用于无人值守定时 |

### 没有云服务器怎么办（L0 到 L3 渐进阶梯）

| 档位 | 适用人群 | 怎么处理微信 IP 白名单 |
| --- | --- | --- |
| **L0 `local_export`** | 没服务器，不想配 `AppSecret` | 跳过微信接口，直接把标题、正文、封面和 30 秒核对卡导出到 `outbox/`，手动贴进公众号后台 |
| **L1 `local_direct`** | 没服务器，用家里或办公电脑 | 直连微信；宽带 IP 偶发变化撞上 `40164` 时，稿件和图片自动暂存 `outbox/`，报错直接给出被拒 IP，加白后运行 `wechat-ops flush` 补推 |
| **L2 `proxy`** | 没服务器，不想隔几天改白名单 | 在 `WECHAT_PROXY_URL` 填一条固定 IP 静态出口代理 |
| **L3 `ssh_bridge`** | 有固定 IP 服务器，用 Muse 云主机 | 仅在固定 IP 服务器放 `0600` 凭证，Muse 通过 SSH 管道调用远端 `wechat-ops remote-push` |
| **L3 `cloud_direct` / `relay`** | 有固定 IP 服务器，用纯云端沙盒 | 服务端直连微信；本地调用也可以挂 `deploy/nginx-wx-relay.conf.sample`（20 行无状态反代，`access_log off`） |

### 三个常见死坑（提前避开）

- 不要用 Cloudflare Workers 或 Vercel 做微信接口中转，它们的出网 IP 是动态池子，依然会报 `40164`。
- 不要把 `AppSecret`、`access_token` 或生图 API Key 贴进任何大模型聊天窗口。
- 不要指望用「Gemini 定时任务 + Computer Use」跑全自动无人值守班次，联网审批弹窗会卡住最后一步推送。

## 安装与初始化步骤

前置条件：本机或服务器已安装 **Python 3.9+**（或 Docker）。如果要直接推微信草稿箱，先在微信公众平台「设置与开发 → 基本配置」备好 `AppID` 与 `AppSecret`（暂时没有也可以选 L0 成品包模式先跑起来）。

### 第 1 步：下载并安装

源码安装（推荐，零第三方依赖）：

```bash
git clone <YOUR_GITHUB_REPO_URL> wechat-auto-ops-mcp
cd wechat-auto-ops-mcp
pip install -e .
wechat-ops --help
```

预期结果：终端列出 `setup`、`add-account`、`serve`、`doctor`、`flush`、`export-workflows`、`context`、`check`、`drafts`、`push-tietu`、`push-article`、`log`、`remote-push`、`rules` 等子命令。

Docker 启动（适合部署在固定 IP 云服务器上跑 HTTP MCP）：

```bash
docker compose up -d
```

### 第 2 步：运行 5 步交互初始化向导

```bash
wechat-ops setup
```

向导会按顺序问你 5 组问题：
1. 部署档位（`L0_local_export` / `L1_local_direct` / `L2_proxy` / `L3_ssh_bridge` / `L3_cloud_direct` / `L3_relay`）、目标宿主类型，以及是否启用服务端 `generate_image`（选 `openai_compat` 或 `gemini`，API Key 隐藏输入）。
2. 要配置几个公众号，逐个填写显示名、`account_id`、选择行业预设包（`tech-indie` / `lifestyle-travel` / `general`）、一句话简介、目标读者、明确不写的话题。
3. 内容形态（`tietu` / `article` / `tietu,article`）、语气人设与配图策略（`host_native` / `server_generate` / `local_file` / `manual_photo`）。
4. 信源清单（留空保留预设包推荐信源，也可直接填自定义源）和可选的重点地域 `focus_regions`。
5. 发布节奏（`shifts` / `weekly` / `adhoc`）、固定合集，以及微信 `AppID` / `AppSecret`（终端隐藏输入，自动写入 `0600` 文件；L0 和 `L3_ssh_bridge` 调用端会自动跳过本机录入）。

预期结果：配置写入 `~/.wechat-ops-mcp/`，并在 `~/.wechat-ops-mcp/workflows/` 自动编译出全部客户端配置、锁死端点说明与分班次提示词。

### 第 3 步：体检确认

```bash
# 联网全量检查（含公网出口 IP 探测与微信 draft/count 实测）
wechat-ops doctor --rules

# 离线检查（不访问外网，适合刚装好先核对目录和规则）
wechat-ops doctor --offline --rules
```

预期结果：输出包含 `[PASS] accounts`、`[PASS] workflows`、`[PASS] rules:<account_id>`，末尾显示 `结论：检查通过`。

### 第 4 步：接入你的 AI 平台

打开 `~/.wechat-ops-mcp/workflows/clients/`，按你用的平台选对应的那一份直接用：

| 生成的文件 | 对应平台 | 怎么用 |
| --- | --- | --- |
| `muse-cloud-host.md` | Muse 云主机 | 复制安装指令和 SSH 公钥授权步骤，挂载 `--stdio --account <id>` |
| `computer-use-cli.md` | Gemini Computer Use / 本机终端 | 直接复制每条单行命令（`context` / `push-tietu` / `log` 等），图片传本机路径 |
| `claude-cursor-mcp.json` | Claude Code / Cursor / Antigravity / Claude Desktop | 将 `mcpServers` 片段合并到对应客户端配置 |
| `remote-endpoints.md` | Gemini 定时任务 / ChatGPT / Claude Web | 填对应公众号的锁死端点 `https://<域名>/mcp/<account_id>` 完成 OAuth 授权 |

如果是云端 HTTP 部署，需要通过浏览器补录密钥时，访问 `https://<域名>/setup/secrets`（需要 `password.txt` 里的授权口令），直接写入 `0600` 凭证文件，不会经过聊天上下文。

## 不想记命令？直接复制发给 AI 的 5 条提示词

嫌手动敲命令麻烦，可以直接把下面对应那条发给你的 AI 助手。

### 提示词 1：发给 Muse 云主机（自动安装 + 逐题建档 + 配 SSH 中转）

```text
请拉取这个开源仓库：<YOUR_GITHUB_REPO_URL>，执行 `pip install -e .` 并以 `--stdio` 模式挂载（不需要启动 HTTP 服务，也不需要 HTTPS 域名）。
已知 Muse 云主机出口 IP 动态不固定，我有一台固定 IP 云服务器用于微信白名单中转，请按 `L3_ssh_bridge` 档位带我配置。
先检查 `onboarding_status` 和 `list_domain_presets`，然后一次只问我 1 到 2 个问题，帮我建好公众号档案并编译工作流。
硬约束：绝不要向我索取微信 AppSecret 或 API Key，提示我只在固定 IP 云服务器本地录入；完成后跑 `wechat-ops doctor --offline --rules` 把真实输出贴给我。
```

### 提示词 2：发给本地 Agent（Claude Code / Cursor / Antigravity）

```text
帮我在当前机器安装 `wechat-auto-ops-mcp`（仓库：<YOUR_GITHUB_REPO_URL>），用 `pip install -e .` 安装，不要修改我的系统其他环境。
先调用或运行 `onboarding_status` 与 `list_domain_presets`，然后一次只问我 1 到 2 个问题（公众号数量、简介、形态、信源、排班、有无云服务器），等我答完再调用 `upsert_account_config` 和 `compile_automation_workflows`。
完成后运行 `wechat-ops doctor --offline --rules` 和 `ls ~/.wechat-ops-mcp/workflows/clients/`，把真实输出贴给我。绝不要向我索取 AppSecret。
```

### 提示词 3：日常让 AI 跑一轮选题并推草稿

```text
请为公众号 `<account_id>` 执行一轮草稿生产（只建草稿，绝不发表，绝不删除草稿）。
先调用 `get_effective_rules`、`get_operations_manual`、`get_source_rules`、`get_daily_log`、`get_analysis_log` 和 `get_topic_pool`，确认防重复后再选题写稿并准备封面图（按该号 `image_policy` 选择图片通道）。
推草稿后逐篇核对返回的公众号名称、`account_id` 和 `media_id`（L0 模式核对 `job_id`），追加写入 `daily_log`。最后给我复盘摘要、产出清单和待我手动确认的事项（标签标蓝、合集、AI 声明、发表）。
```

### 提示词 4：对文案或封面不满意时，固化成长期规则

```text
刚才这篇内容我对以下地方不满意：<写下具体问题，例如“封面别放巨型数字”“语气太像新闻播报”>。
先帮我判断哪些能左移成 `profile.md` 硬参数，哪些该覆盖写入 `style_overrides.md` 对应槽位（不要在文末乱堆补丁）。
如果我顺手贴出了「AI 初稿」和「我改好的终稿」，请先调用 `learn_from_edit(apply=False)` 列出提取到的 1 到 3 条差异规则给我确认；我确认后再落盘，并把返回的 `snapshot_id` 和 `audit_rules` 结果告诉我。
```

### 提示词 5：改完规则发现数据变差，一键回滚

```text
查看公众号 `<account_id>` 最近的规则变更历史（调用 `list_rule_history`），把每次改动的时间和快照 ID 列给我；等我选定要退回的版本后，调用 `rollback_rule_update` 恢复，再重新调用 `get_effective_rules` 证实已退回。
```

## 命令行完整速查

所有子命令均支持顶层参数 `--home <DIR>` 临时指定数据目录（默认读取 `WECHAT_OPS_HOME` 或 `~/.wechat-ops-mcp`）。

### 交互建档与账号管理

```bash
wechat-ops setup                                         # 5 步交互式初始化向导（加 --offline 跳过外网探测）
wechat-ops add-account <id> --name "名称" --preset tech-indie --modes tietu,article --schedule shifts
```

### 启动服务与编译工作流

```bash
wechat-ops serve --stdio --account <id>                  # stdio 模式（本地 Agent / Muse 云主机，允许本地图片路径）
wechat-ops serve --host 127.0.0.1 --port 18787           # HTTP + OAuth 2.1 模式（含完整 chunked POST 解码）
wechat-ops export-workflows --archetypes muse,computer_use,cloud_remote,local_agent
```

### 体检与 Outbox 防丢稿补推

```bash
wechat-ops doctor --rules                                # 全量体检 + 规则膨胀审计（可加 --offline / --account <id>）
wechat-ops flush                                         # 幂等补推所有 pending_ip / failed 任务
wechat-ops flush --account <id> --job-id <job_id>        # 只补推指定任务（零 Token 重算）
```

### 一行确定性操作（本机终端 / Gemini Computer Use）

```bash
wechat-ops context <id> --archetype computer_use         # 一次拉齐执行指令、三层生效规则与最近日志
wechat-ops check <id>                                    # 只读检查微信草稿箱连通性（draft/count）
wechat-ops drafts <id> --offset 0 --count 20             # 只读盘点草稿箱列表
wechat-ops push-tietu <id> --title "标题" --content-file body.txt --image /abs/cover.png
wechat-ops push-article <id> --title "标题" --html-file body.html --cover /abs/cover.jpg --image /abs/fig1.png
wechat-ops log <id> daily --text "已推标题 | media_id=..." # 可选日志名：daily / analysis / topic_pool / pending
```

`push-tietu` 和 `push-article` 可加 `--export-only` 强制只导出本地成品包不调微信接口。

### 规则查看、审计与回滚

```bash
wechat-ops rules show <id>                               # 查看三层合并后的生效规则
wechat-ops rules history <id>                            # 列出 .history/ 可回滚快照
wechat-ops rules rollback <id> --snapshot-id <snap_id>   # 恢复指定快照（不传则回滚最新一份）
wechat-ops rules audit <id>                              # 检查体积(>4KB)、条数(>25)、重复项与范例数(>3)
```

### 远端接收器（L3 SSH 桥接内部调用）

```bash
wechat-ops remote-push                                   # 运行在固定 IP 服务器，从 stdin 接收 JSON 并直推微信
```

## 统一图片引用 `ImageRef` 与服务端生图

推送工具按宿主环境接受 4 种图片引用：

1. `asset://<id>`：调用服务端 `generate_image` 后返回的短句柄（默认 TTL 24 小时），像素 0 字节经过大模型上下文。内置两种适配器：
   - `openai_compat`：兼容 OpenAI Images 及各类聚合/中转端点（`POST {base_url}/images/generations`，兼容 `b64_json` 与 `url`）。
   - `gemini`：Google Gemini / Imagen 官方 REST API（模型名以 `imagen-` 开头走 `:predict`，其余生图模型走 `:generateContent`）。
2. `https://...` / `gdrive://<FILE_ID>`：公网图床直链或 Google Drive 分享链接（自动识别 `file/d/...`、`open?id=...`、`uc?id=...` 与 `gdrive://` 并转为 `uc?export=download` 直链）。
3. `file://...` 或绝对路径：仅在 `--stdio` 模式与本机 CLI 中启用，HTTP 模式硬拦截。
4. `base64`：兼容兜底；解码失败时直接给出报错提示，建议云端沙盒改用 `gdrive://`、`https://` 或 `asset://`。

## 后期怎么改规则与升级（三层继承 + 数据隔离）

所有可变数据默认放在 `~/.wechat-ops-mcp/`，与代码仓库物理分离，执行 `git pull` 或升级包版本不会覆盖你的配置、密钥与历史日志：

```text
~/.wechat-ops-mcp/
  config.json                 # 全局档位、宿主原型、ssh_bridge、生图 provider（不含密钥）
  secrets/mcp_accounts.json   # 0600 权限，微信 AppID/AppSecret 与生图 API Key
  ops/
    shared/overrides/         # 第 2 层：用户全局覆写（同名文件覆盖内置默认）
    accounts/<account_id>/    # 第 3 层：profile.md、style_overrides.md、manual.md、sources.md、logs/、.history/
  outbox/                     # L0 成品包与 L1 40164 暂存发件箱
  tmp_assets/                 # asset:// 临时图（默认 TTL 24 小时）
  workflows/                  # 自动编译的客户端配置、锁死端点、提示词与定时脚本
  state/                      # OAuth token 与授权口令
```

规则优先级从低到高：
1. **内置默认层**（`src/wechat_ops_mcp/assets/shared/`）：保留贴图封面四条铁律、事实七锚、标题留缺口、6 步润色、四道去 AI 味规范、长图文规范与 `ops_methodology.md`。
2. **用户全局覆写层**（`~/.wechat-ops-mcp/ops/shared/overrides/`）：同名文件覆写默认规范，影响所有号。
3. **单号专属层**（`profile.md` 硬参数 + `style_overrides.md` 四个固定槽位：封面风格覆写、标题偏好覆写、正文语气覆写、最多 3 组正反对比范例）：冲突时以此层为准。

生产环境稳定后设置 `MCP_READONLY_CONFIG=1`，可锁定 `upsert_account_config`、`apply_rule_update`、`learn_from_edit(apply=True)`、`rollback_rule_update` 和 `compile_automation_workflows`，避免定时任务误改规则。

## 常见报错排错表

| 报错或现象 | 原因 | 解决方法 |
| --- | --- | --- |
| `errcode=40164`（白名单拦截） | 调用端公网出口 IP 不在微信公众号白名单内 | 从报错文案复制检测到的 IP，到微信后台「基本配置 → IP 白名单」追加保存，再运行 `wechat-ops flush` 补推 `outbox` |
| `Google Drive 返回了网页而非图片数据` | 文件没有公开查看权限，下载到了登录页 | 在 Google Drive 将文件共享权限设为「知道链接的任何人可查看」，或改用公网图床直链 |
| `不是合法 Base64 或图片引用` | 纯云端沙盒把大图序列化成 Base64 时触发长度截断 | 改用 `gdrive://`、`https://` 图床直链，或开启服务端 `generate_image` 传 `asset://` |
| `安全拦截：在远程 HTTP 模式下禁止读取本地文件路径` | 通过远程 HTTP `/mcp` 传了 `file://` 或绝对路径 | 本机/Muse 云主机请改用 `--stdio` 或 CLI；纯云端请改用 `asset://`、`gdrive://` 或 `https://` |
| `当前服务处于只读配置模式（MCP_READONLY_CONFIG=1）` | 开启了配置与规则修改锁 | 确认需要修改规则时将 `MCP_READONLY_CONFIG` 改为 `0` 后重启服务 |
| 凭证文件权限提示过宽 | `mcp_accounts.json` 权限大于 `0600` | 运行 `chmod 600 ~/.wechat-ops-mcp/secrets/mcp_accounts.json` |

## 常用环境变量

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

## 测试与许可

运行全量标准库自动化测试：

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

License: MIT
