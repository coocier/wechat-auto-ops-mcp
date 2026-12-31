# Muse 云主机实战指南（7x24 无人值守主力）

Muse 自带独立云主机，生成的文件与图片保存在 Muse 云主机磁盘上。因此：
- **不需要**公网 HTTPS 域名、Nginx 或 Cloudflare Tunnel。
- **需要**解决 Muse 出口 IP 动态不固定导致的微信 `40164` 白名单拦截。

推荐架构：`Muse 云主机 (--stdio)` + `L3_ssh_bridge`（通过 SSH 加密管道把草稿和图片二进制流发给你自己的固定 IP 云服务器执行 `wechat-ops remote-push`，`AppSecret` 绝不进入 Muse）。

## 没有固定 IP 云服务器怎么办

如果手头暂时没有云服务器，可将 `global.infra_tier` 改为：
- `L2_proxy`：在 `wechat_proxy_url` 填写一条静态出口代理。
- `L0_local_export`：只导出成品包到 `outbox/`，手动贴进后台。

## 步骤 1：在你的固定 IP 云服务器上配置接收端

1. 将该服务器的固定公网 IP 加入微信公众号「设置与开发 → 基本配置 → IP 白名单」。
2. 在服务器上安装本包：

```bash
git clone <YOUR_GITHUB_REPO_URL> wechat-auto-ops-mcp
cd wechat-auto-ops-mcp
pip install -e .
```

3. 只在这台固定 IP 服务器上录入微信凭证（权限自动设为 `0600`）：

```bash
wechat-ops set-secret --account <account_id>
```

4. 把 Muse 云主机的 SSH 公钥追加到服务器 `~/.ssh/authorized_keys`，并确认从 Muse 执行 `ssh -p <port> <user>@<host> "wechat-ops --help"` 可以无密码连通。

## 步骤 2：在 Muse 云主机上安装并应用配置

在 Muse 中执行安装并初始化模板（或把下方安装指令发给 Muse）：

```bash
git clone <YOUR_GITHUB_REPO_URL> wechat-auto-ops-mcp
cd wechat-auto-ops-mcp
pip install -e .
wechat-ops init
```

编辑 Muse 云主机上的 `~/.wechat-ops-mcp/wechat-ops.yaml`：
- `global.infra_tier: L3_ssh_bridge`
- `global.host_archetypes: [muse]`
- `global.ssh_bridge.host`: 你的固定 IP 云服务器地址
- `global.ssh_bridge.user`: SSH 用户名（如 `root` 或专用部署用户）
- `global.ssh_bridge.port`: SSH 端口（默认 `22`）
- `global.ssh_bridge.key_path`: SSH 私钥路径（留空则使用默认 `~/.ssh/`）
- 账号 `image_policy`: `host_native`

应用配置并离线体检：

```bash
wechat-ops apply --offline
```

## 步骤 3：挂载 `--stdio` 并验收

按 `~/.wechat-ops-mcp/workflows/clients/muse-cloud-host.md` 在 Muse 中挂载：

```bash
wechat-ops serve --stdio --account <account_id>
```

验收检查：
1. 在 Muse 调用 `get_status`，确认返回 `infra_tier: L3_ssh_bridge` 且 `凭证就绪：是`。
2. 在 Muse 调用 `check_wechat`，确认通过 SSH 管道从固定 IP 服务器返回微信草稿箱计数。
3. 正式排班提示词位于 `~/.wechat-ops-mcp/workflows/prompts/<account_id>_*_muse.md`。

## 直接复制给 Muse 的启动提示词

```text
请拉取 <YOUR_GITHUB_REPO_URL> 并执行 `pip install -e .`，不要启动 HTTP 服务或配置 HTTPS 域名。
按 `L3_ssh_bridge` 模式帮我运行 `wechat-ops init` 生成 `wechat-ops.yaml`，我会填好我的固定 IP 云服务器 SSH 信息后让你执行 `wechat-ops apply --offline`。
硬约束：绝不要向我索取微信 AppSecret 或 API Key，这些密钥我只会放在固定 IP 服务器本地。完成后跑 `wechat-ops doctor --offline --rules` 并把真实输出贴给我。
```
