# wechat-auto-ops-mcp

开源、通用、零强制依赖（纯 Python 3.9+ 标准库）的多公众号运营与草稿箱发布 MCP 服务。

- **只建草稿，绝不发表，绝不删除草稿**
- **0 账号冷启动 + 5 步交互式建档**（CLI 向导与远程 MCP 对话双入口互通）
- **保留并提纯实战方法论**：贴图封面四条铁律 / 事实七锚 / 标题留缺口 / 6 步润色 / 四道去 AI 味 / 科学复盘与动态信源调权
- **统一 `ImageRef` 媒体层（双拓扑覆盖）**：
  - **拓扑 1（同机直连，无需 HTTPS 域名）**：Muse 云主机直装、**Gemini Computer Use（Mac/PC 本机授权）**、本地 Agent/IDE（均支持 `--stdio` 与一行确定性 CLI，直读本机磁盘路径，**0 Base64 膨胀**）。
  - **拓扑 2（纯云端隔离沙盒，需 HTTPS 域名）**：未开 Computer Use 的 Gemini 网页/手机端定时任务、ChatGPT/Claude Web（服务端 `generate_image` → `asset://` 短句柄）。
- **无云服务器也能跑（L0 → L3 渐进阶梯 + `Outbox` 防丢稿）**
- **三层规则继承覆写 + Diff 学习 + 一键回滚**

## 3 分钟快速上手

```bash
# 1. 安装（零第三方依赖，Python 3.9+）
pip install -e .

# 2. 启动 5 步交互式配置向导（自动建档 + 安全录凭证 + 编译发布流 + 体检）
wechat-ops setup

# 3. 体检 / 补推 / 启动服务
wechat-ops doctor --rules
wechat-ops flush
wechat-ops serve --stdio --account <account_id>   # 本地 Agent / Muse 云主机模式
wechat-ops serve --host 127.0.0.1 --port 18787    # 远程 HTTP + OAuth 模式（拓扑 2）

# 4. 一行确定性 CLI（Gemini Computer Use / 本机终端免 HTTPS 直调，图片直传磁盘路径）
wechat-ops context <account_id> --archetype computer_use
wechat-ops push-tietu <account_id> --title "标题" --content-file body.txt --image /abs/path/cover.png
wechat-ops push-article <account_id> --title "标题" --html-file body.html --cover /abs/path/cover.jpg
wechat-ops check <account_id>
wechat-ops drafts <account_id>
wechat-ops log <account_id> daily --text "已推记录"
```

或使用 Docker 一键启动：

```bash
docker compose up -d
```

## 无云服务器怎么选？（L0 → L3 渐进阶梯）

| 档位 | 适用场景 | 怎么处理微信 IP 白名单 |
| --- | --- | --- |
| **L0 `local_export`** | 没服务器、不想折腾 `AppSecret` | 跳过微信 API，自动产出本地成品包（`outbox/.../DELIVERY.md` + 图片） |
| **L1 `local_direct`** | 没服务器、家里/办公电脑运行 | 直连微信；家宽 IP 偶发变更撞上 `40164` 时，自动提取出口 IP 并暂存 `Outbox`，加白后 `wechat-ops flush` 一键补推 |
| **L2 `proxy`** | 没服务器、不想管 IP 变动 | 填写静态出口代理 `WECHAT_PROXY_URL` |
| **L3 `ssh_bridge`** | **Muse 云主机（7×24 全自动推荐主力）** | **免域名、免 Nginx、免 Base64、`AppSecret` 不进 Muse**：Muse 将云主机磁盘图片通过 SSH 管道直传你的固定 IP 服务器执行 `wechat-ops remote-push` |
| **L3 `cloud_direct` / `relay`** | 有固定 IP 云服务器 / 7×24 云端助理（如 Gemini 定时任务） | 服务端直连微信或挂 20 行无状态 `deploy/nginx-wx-relay.conf.sample` |

> **实测验证后的 4 种使用组合选型（按真实边界诚实标注）**
> 1. **Muse 云主机 + `L3_ssh_bridge`（当前 7×24 全自动最稳主力）**：Muse 本身是云端 VPS（产物在 Muse 云主机磁盘，不在 Mac），装在 Muse 内无需 HTTPS 域名；但因 Muse 出口 IP 动态不固定，需将 Muse 公钥加入你的固定 IP 云服务器，由 SSH 通道加密推送到 `wechat-ops remote-push` 完成微信直推。
> 2. **Gemini 定时任务 + Google Drive / 公网图床 URL（复用 Gemini 会员额度）**：需要公网 HTTPS 域名；本服务原生支持把 `drive.google.com` 分享链接或 `gdrive://<FILE_ID>` 自动转为直链下载，无需额外生图 API 费用（若文件未公开查看会自动报错提示）。
> 3. **Gemini 定时任务 + 服务端 `generate_image`（`asset://`）**：工程最稳定、真正 7×24 无人值守，但会消耗独立的 OpenAI / Google AI Studio API 额度。
> 4. **Gemini + Computer Use / 本地 Agent（Mac/PC）**：无需 HTTPS 域名、直传本机图片路径；但**经实测，Gemini Computer Use 在执行联网推送时会强制弹出人工安全审批，且依赖 Mac 常亮在线、定时窗口近似，因此仅适合「人在线时的半自动单次推送」，不适合无人值守定时班次**。

## 统一图片引用 `ImageRef` 与服务端生图

推送工具支持 4 种图片引用，按宿主环境自动选最优解：
1. `asset://<id>`：调用服务端 `generate_image` 生成后返回的短句柄（**纯云端沙盒推荐，像素 0 字节经过大模型上下文**）。首发内置两种通用适配器：
   - `openai_compat`：兼容 OpenAI Images 及各类中转/聚合端点（`/images/generations`，支持 `b64_json` 与 `url`）
   - `gemini`：Google Gemini / Imagen 官方 REST API（`imagen-*` 走 `:predict`，其余生图模型走 `:generateContent`）
2. `https://...` / `gdrive://<FILE_ID>`：公网图床直链或 **Google Drive 分享链接**（自动转 `uc?export=download` 直链并检测是否开启公开查看；适合复用 Gemini 会员额度）。
3. `file://...` 或绝对路径：**在 `--stdio` 模式启用（含 Muse 云主机内安装与本地 Agent）**，像素不经大模型上下文；远程 HTTP 模式硬拦截。
4. `base64`：兼容兜底；解码失败时返回定向诊断，提示云端沙盒改用 `asset://` 或 `https://`。

## 目录隔离与安全红线

所有可变数据默认存储在 `WECHAT_OPS_HOME`（`~/.wechat-ops-mcp/`），与代码仓库物理分离，升级代码不丢配置与日志：

```text
~/.wechat-ops-mcp/
  config.json                 # 全局设置（档位、宿主原型、生图 provider，不含密钥）
  secrets/mcp_accounts.json   # 0600 权限，纯密钥，绝不进 Git、绝不经 AI 对话
  ops/
    shared/overrides/         # 第 2 层：用户全局规则覆写（可选）
    accounts/<account_id>/    # 第 3 层：profile.md、style_overrides.md、manual.md、sources.md、logs/、.history/
  outbox/                     # L0 成品包与 L1 40164 暂存发件箱
  tmp_assets/                 # asset:// 临时图（默认 TTL 24 小时）
  workflows/                  # 自动编译的客户端配置、锁死端点、班次 Prompt 与定时脚本
  state/                      # OAuth token 与授权口令
```

生产环境稳定后可设置 `MCP_READONLY_CONFIG=1` 锁定配置与规则修改工具；远程录入密钥可使用带授权口令的 `/setup/secrets` 页面。

## 三层规则继承与后期迭代

1. **内置默认层**（`src/wechat_ops_mcp/assets/shared/`）：贴图规范、长图文规范、运营方法论、四道去 AI 味规范。
2. **用户全局覆写层**（`~/.wechat-ops-mcp/ops/shared/overrides/`）：同名文件覆写全局默认。
3. **单号专属层**（`profile.md` 硬参数 + `style_overrides.md` 软品味槽位）：冲突时最高优先级。

日常可通过 MCP 工具 `apply_rule_update`、`learn_from_edit`（最多保留 3 组范例）、`rollback_rule_update`、`audit_rules` 或 CLI `wechat-ops rules {show|history|rollback|audit}` 进行可审计、可回滚的持续迭代。

## 测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

MIT
