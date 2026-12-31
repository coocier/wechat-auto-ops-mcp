# Muse 自动化流水线（唯一官方维护路径）

本仓库只在代码和流程层面完整打通 **Muse** 这一条自动化路径。核心 MCP 服务负责内容规则、日志、草稿推送与 Outbox，本目录放 Muse 专用的安装步骤、技能文件、排班提示词和配置范例。

## 为什么选 Muse + `ssh_bridge`

- Muse 自带独立云主机，生成的文件与封面图落在云主机磁盘上，挂载核心 `--stdio` MCP 时可以直接传本地文件路径，**不需要公网 HTTPS 域名、Nginx 或 Cloudflare Tunnel**，也没有大图 Base64 截断问题。
- 但 Muse 云主机的出口 IP 是动态不固定的，直连微信公众平台接口会触发 `40164` IP 白名单拦截。
- 所以官方方案固定为：`Muse 云主机 (--stdio)` + `ssh_bridge`（通过 SSH 加密管道把草稿载荷和图片字节流交给**你自己的固定 IP 云服务器**执行 `wechat-ops remote-push`，微信 `AppSecret` 绝不进入 Muse）。

## 步骤 1：在固定 IP 云服务器上配置接收端

1. 将这台云服务器的固定公网 IP 加入微信公众号后台「设置与开发 → 基本配置 → IP 白名单」。
2. 在服务器上安装核心包：

```bash
git clone <YOUR_GITHUB_REPO_URL> wechat-auto-ops-mcp
cd wechat-auto-ops-mcp
pip install -e .
```

3. 只在这台固定 IP 服务器录入微信凭证（自动设为 `0600` 权限，不要发给 Muse）：

```bash
wechat-ops set-secret --account <account_id>
```

4. 把 Muse 云主机的 SSH 公钥追加到服务器的 `~/.ssh/authorized_keys`，并从 Muse 云主机实测免密连通：

```bash
ssh -p <port> <user>@<host> "wechat-ops --help"
```

## 步骤 2：在 Muse 云主机安装并应用配置

在 Muse 云主机执行：

```bash
git clone <YOUR_GITHUB_REPO_URL> wechat-auto-ops-mcp
cd wechat-auto-ops-mcp
pip install -e .
wechat-ops init
```

参考 [wechat-ops.muse.yaml](wechat-ops.muse.yaml) 编辑 `~/.wechat-ops-mcp/wechat-ops.yaml`，核心字段如下：

- `global.delivery_mode: ssh_bridge`
- `global.ssh_bridge.host`: 你的固定 IP 云服务器 IP 或域名
- `global.ssh_bridge.user`: SSH 登录用户（如 `root` 或专用低权限用户）
- `global.ssh_bridge.port`: SSH 端口（默认 `22`）
- `global.ssh_bridge.key_path`: SSH 私钥路径（留空则用 `~/.ssh/` 默认私钥）
- 账号 `image_policy`: `host_native`（使用 Muse 内置生图，传本地磁盘路径）

校验并应用：

```bash
wechat-ops apply --offline
```

## 步骤 3：挂载核心 stdio MCP 并导入技能与排班

在 Muse 中挂载核心 MCP（锁死单个账号用 `--account <account_id>`，多账号可去掉 `--account`）：

```bash
wechat-ops serve --stdio --account <account_id>
```

- 将本目录的 [SKILL.md](SKILL.md) 与 `references/` 提供给 Muse 作为运营技能。
- 复制 [prompts.md](prompts.md) 中的早/晚班提示词配置 Muse 定时任务。

## 步骤 4：3 步验收

1. 让 Muse 调用 `get_status`，确认返回 `出口模式：ssh_bridge` 且 `凭证就绪：是`。
2. 让 Muse 调用 `check_wechat`，确认通过 SSH 管道从固定 IP 服务器返回草稿箱数量。
3. 跑一轮试稿（只建草稿不发表），去公众号草稿箱确认标题、正文与封面正常显示，同时确认 `logs/daily_log.md` 已追加记录。

## 没有固定 IP 云服务器怎么办

暂时没有自有 VPS 时，将 `wechat-ops.yaml` 中的 `global.delivery_mode` 改为下面二选一，其余流程不变：

- `local_export`：免密钥、免服务器，只把成品包和 30 秒核对卡导出到 `~/.wechat-ops-mcp/outbox/`，手动贴进公众号后台。
- `direct` + `global.wechat_proxy_url`：填写一条固定 IP 静态出口代理，把该代理 IP 加进微信白名单（并在 Muse 上通过 `wechat-ops set-secret` 录入凭证）。

## 相关文件

- 技能入口：[SKILL.md](SKILL.md)
- 模板建档流程：[references/onboarding-flow.md](references/onboarding-flow.md)
- 规则迭代与回滚：[references/rule-iteration.md](references/rule-iteration.md)
- 常用提示词：[prompts.md](prompts.md)
- 配置范例：[wechat-ops.muse.yaml](wechat-ops.muse.yaml)
- 核心 MCP 契约：[../../docs/core-mcp.md](../../docs/core-mcp.md)
