"""Compile Archetype A/B/C automation workflow bundles under <WECHAT_OPS_HOME>/workflows/."""
import json
import os
import secrets
import sys


def compile_workflows(store, paths, base_url=None, archetypes=None):
    """Generate ready-to-paste client configs, locked endpoints, shift prompts & schedules."""
    gcfg = paths.load_global_config()
    accounts = store.list_accounts()
    if not accounts:
        raise ValueError("尚未配置任何公众号，无法编译自动化发布流")

    resolved_base = (base_url or gcfg.get("base_url") or "https://mcp.example.com").rstrip("/")
    target_archetypes = list(archetypes or gcfg.get("host_archetypes") or ["muse"])
    wf_dir = paths.workflows_dir
    clients_dir = os.path.join(wf_dir, "clients")
    prompts_dir = os.path.join(wf_dir, "prompts")
    sched_dir = os.path.join(wf_dir, "schedules")
    for d in (wf_dir, clients_dir, prompts_dir, sched_dir):
        os.makedirs(d, exist_ok=True)

    python_bin = sys.executable or "python3"
    generated = []

    # 1. Local Agent / IDE mcpServers JSON (Archetype C)
    mcp_servers = {}
    for acct in accounts:
        aid = acct["account_id"]
        mcp_servers[f"wechat-ops-{aid}"] = {
            "command": python_bin,
            "args": ["-m", "wechat_ops_mcp", "serve", "--stdio", "--account", aid],
            "env": {"WECHAT_OPS_HOME": paths.home_dir},
        }
    mcp_json_path = os.path.join(clients_dir, "claude-cursor-mcp.json")
    with open(mcp_json_path, "w", encoding="utf-8") as f:
        json.dump({"mcpServers": mcp_servers}, f, ensure_ascii=False, indent=2)
    generated.append(mcp_json_path)

    # 1b. OpenCode native opencode.json local MCP snippet
    opencode_mcp = {}
    for acct in accounts:
        aid = acct["account_id"]
        opencode_mcp[f"wechat-ops-{aid}"] = {
            "type": "local",
            "command": [python_bin, "-m", "wechat_ops_mcp", "serve", "--stdio", "--account", aid],
            "enabled": True,
            "environment": {"WECHAT_OPS_HOME": paths.home_dir},
        }
    opencode_json_path = os.path.join(clients_dir, "opencode-mcp.json")
    with open(opencode_json_path, "w", encoding="utf-8") as f:
        json.dump(
            {"$schema": "https://opencode.ai/config.json", "mcp": opencode_mcp},
            f,
            ensure_ascii=False,
            indent=2,
        )
    generated.append(opencode_json_path)

    # 2. Muse cloud-host direct install guide (Archetype A: NO HTTPS domain required)
    muse_lines = [
        "# Muse 云主机直装指南（无需 HTTPS 域名）",
        "",
        "> Muse 自带独立云主机环境，**不需要公网 HTTPS 域名、Nginx 或 Cloudflare Tunnel**。",
        "> 直接把本开源仓库的 GitHub 地址发给 Muse，让它在云主机内本地安装并挂载 `--stdio` 即可。",
        "",
        "## 直接复制给 Muse 的安装指令",
        "",
        "```text",
        "请拉取 wechat-auto-ops-mcp 仓库并执行 `pip install -e .`。",
        "安装后以 `--stdio` 模式挂载本工具（无需启动 HTTP 服务或配置 HTTPS 域名）。",
        f"数据目录设置为 `WECHAT_OPS_HOME={paths.home_dir}`（或在云主机中使用默认 `~/.wechat-ops-mcp`）。",
        "```",
        "",
        "## 已配置公众号的挂载参数",
        "",
    ]
    for acct in accounts:
        aid = acct["account_id"]
        muse_lines.append(
            f"- **{acct.get('name', aid)}**（`{aid}`）：`wechat-ops serve --stdio --account {aid}`"
        )
    muse_lines.extend(
        [
            "",
            "## 图片通道与微信固定 IP 中转（重要）",
            "",
            "- **工作模式真相**：Muse 本身是一台托管云端 VPS，生成的所有文案和图片都存在 Muse 云主机磁盘上（不在你的 Mac 本地）。装在 Muse 云主机内部确实**不需要公网 HTTPS 域名**，但 **Muse 云主机的出口 IP 是动态不固定的**，无法直接通过微信 `40164` IP 白名单。",
            "- **首选方案：`L3_ssh_bridge`（SSH 直连你自己的固定 IP 云服务器，免域名/免 Nginx/AppSecret 不进 Muse）**：",
            "  1. 在你自己的固定 IP 云服务器安装本包，只在服务器配置 `0600` 权限的 `secrets/mcp_accounts.json`，并将该服务器固定 IP 加入微信公众平台白名单；",
            "  2. 把 Muse 云主机的 SSH 公钥加入你固定 IP 云服务器的 `~/.ssh/authorized_keys`；",
            "  3. 在 Muse 云主机配置 `infra_tier: \"L3_ssh_bridge\"` 与 `ssh_bridge.{host,user,port,key_path}`，Muse 会通过 SSH 加密管道把本地图片二进制流与草稿载荷发给固定 IP 服务器执行 `wechat-ops remote-push`，原路拿回 `media_id`。",
            "- **无自有 VPS 的退路**：如果手头没有固定 IP 云服务器，可改用 `L2_proxy`（廉价静态出口代理）或 `L0_local_export`（导出成品包）。",
        ]
    )
    muse_guide_path = os.path.join(clients_dir, "muse-cloud-host.md")
    with open(muse_guide_path, "w", encoding="utf-8") as f:
        f.write("\n".join(muse_lines) + "\n")
    generated.append(muse_guide_path)

    # 2b. Gemini Computer Use / Local Shell deterministic CLI Feature Map (NO HTTPS domain required)
    cu_lines = [
        "# Gemini Computer Use / 本机终端确定性 CLI 功能地图（无需 HTTPS 域名）",
        "",
        "> 适用场景：在你的 Mac/PC 上安装 `wechat-auto-ops-mcp` 后，授权 **Gemini Computer Use**（或任意本机终端 Agent）直接执行命令。",
        "> **实测边界提醒**：Gemini + Computer Use 目前仅适合**人在线时的半自动单次推送**，**不建议用于无人值守定时全自动班次**（原因：① 联网操作必触发人工安全审批弹窗；② 强依赖电脑不休眠在线；③ 定时触发为近似时间窗且缺乏工程级重试）。无人值守 7×24 推荐走 **Muse 云主机 + `L3_ssh_bridge`**。",
        "> **核心优势**：不需要公网 HTTPS 域名、不需要 Nginx、不需要 Cloudflare Tunnel；图片直接传本机磁盘路径，**0 字节 Base64 经过大模型上下文**。",
        "",
        "## 通用命令速查（逐号绑定）",
        "",
    ]
    for acct in accounts:
        aid = acct["account_id"]
        cu_lines.extend(
            [
                f"### {acct.get('name', aid)}（`{aid}`）",
                "",
                "```bash",
                f"# 1. 一次拉齐执行指令 + 生效规则 + 最近防重复日志",
                f"wechat-ops context {aid} --archetype computer_use",
                "",
                f"# 2. 只读检查微信接口 / 盘点草稿箱",
                f"wechat-ops check {aid}",
                f"wechat-ops drafts {aid}",
                "",
                f"# 3. 推贴图草稿（直接传本机图片绝对路径，零 Base64）",
                f"wechat-ops push-tietu {aid} --title \"标题\" --content-file /path/to/content.txt --image /path/to/cover.png",
                "",
                f"# 4. 推长图文草稿（内嵌图用 {{{{img1}}}}..{{{{imgN}}}}）",
                f"wechat-ops push-article {aid} --title \"标题\" --html-file /path/to/article.html --cover /path/to/cover.jpg",
                "",
                f"# 5. 追加日志 / IP 变动加白后一键补推 Outbox",
                f"wechat-ops log {aid} daily --text \"已推标题 | media_id=...\"",
                f"wechat-ops flush --account {aid}",
                "```",
                "",
            ]
        )
    cu_lines.extend(
        [
            "## 补充说明",
            "",
            "- 如使用 MCP `--stdio` 模式同样无需 HTTPS 域名，挂载参数见 `clients/claude-cursor-mcp.json`。",
            "- 若本机宽带出口 IP 变动触发 `40164`，稿件与图片会自动暂存 `outbox/`，加白后跑 `wechat-ops flush` 补推即可。",
        ]
    )
    cu_path = os.path.join(clients_dir, "computer-use-cli.md")
    with open(cu_path, "w", encoding="utf-8") as f:
        f.write("\n".join(cu_lines) + "\n")
    generated.append(cu_path)

    # 3. Remote locked endpoints guide (for Topology 2: pure cloud sandboxes requiring HTTPS)
    ep_lines = [
        "# 远程 HTTPS MCP 连接器清单（防串号锁死端点）",
        "",
        "> 仅面向 **拓扑 2：纯云端隔离沙盒**（未开启 Computer Use 的 Gemini 网页/手机端定时任务、ChatGPT / Claude Web 等，必须有公网 HTTPS 域名）。",
        "> **拓扑 1 用户注意**：**Muse（自带云主机）**、**Gemini + Computer Use（Mac/PC 本机授权）** 与 **本地 Agent/IDE** 均**不需要公网 HTTPS 域名**，请优先分别查看 `muse-cloud-host.md`、`computer-use-cli.md` 与 `claude-cursor-mcp.json`。",
        "",
        "| 公众号 | `account_id` | 锁死端点 URL | 内容形态 | 推荐生图策略 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for acct in accounts:
        aid = acct["account_id"]
        modes = ", ".join(acct.get("content_modes", []))
        ep_lines.append(
            f"| {acct.get('name', aid)} | `{aid}` | `{resolved_base}/mcp/{aid}` | {modes} | `{acct.get('image_policy', 'host_native')}` |"
        )
    ep_lines.extend(
        [
            "",
            "## 平台配置要点",
            "",
            "- **拓扑 1（无需 HTTPS 域名）**：Muse 云主机直装看 `clients/muse-cloud-host.md`；Gemini Computer Use 本机授权看 `clients/computer-use-cli.md`；本地 IDE/Agent 看 `clients/claude-cursor-mcp.json`。",
            "- **拓扑 2（纯云端隔离沙盒：未开 Computer Use 的 Gemini 定时任务 / ChatGPT / Claude Web）**：",
            "  - **必须提供公网 HTTPS 域名**；Nginx 反代务必保持 `proxy_request_buffering off;`（本服务已内置完整 `Transfer-Encoding: chunked` 解码）。",
            "  - **禁止把大图转成 Base64 塞进对话参数**；生图与传图提供 3 条已验证方案：",
            "    1. **公网图床 URL（复用 Gemini 会员额度）**：生图后上传公网图床，传 `https://...` 给服务端下载。",
            "    2. **Google Drive 生态中转（复用 Gemini 会员额度）**：图片存入 Google Drive 并开启「知道链接的任何人可查看」，直接传分享链接或 `gdrive://<FILE_ID>`，本服务原生自动转直链下载（若返回登录网页会自动报错提醒）。",
            "    3. **服务端 `generate_image` → `asset://`（工程最稳，消耗独立 API 额度）**：由自有固定 IP 服务器直接调 OpenAI Images 兼容接口或 Google AI Studio / Imagen API。",
            "- **仅针对拓扑 2 的无 VPS 临时尝鲜**：本地运行 `wechat-ops serve --host 127.0.0.1 --port 18787` 后，可用 `cloudflared tunnel --url http://127.0.0.1:18787` 暴露临时 HTTPS 域名接入测试。",
        ]
    )
    ep_path = os.path.join(clients_dir, "remote-endpoints.md")
    with open(ep_path, "w", encoding="utf-8") as f:
        f.write("\n".join(ep_lines) + "\n")
    generated.append(ep_path)

    # 3. Per-account x per-shift x per-archetype prompts
    for acct in accounts:
        aid = acct["account_id"]
        shifts = acct.get("shifts") if isinstance(acct.get("shifts"), dict) else {}
        shift_keys = list(shifts.keys()) if (acct.get("schedule_mode") == "shifts" and shifts) else ["default"]
        for arch in target_archetypes:
            for sk in shift_keys:
                prompt_text = store.build_run_instructions(
                    aid,
                    shift=None if sk == "default" else sk,
                    host_archetype=arch,
                )
                fn = f"{aid}_{sk}_{arch}.md"
                p_path = os.path.join(prompts_dir, fn)
                with open(p_path, "w", encoding="utf-8") as f:
                    f.write(prompt_text + "\n")
                generated.append(p_path)

    # 4. Schedules (crontab + launchd + stateless relay sample)
    cron_lines = [
        "# wechat-auto-ops-mcp 定时任务示例（L1/L2 本机补推与体检）",
        "# 请根据需要替换路径与执行时间",
        f"30 9 * * * WECHAT_OPS_HOME={paths.home_dir} {python_bin} -m wechat_ops_mcp flush",
        f"0 10 * * 1 WECHAT_OPS_HOME={paths.home_dir} {python_bin} -m wechat_ops_mcp doctor --rules",
    ]
    cron_path = os.path.join(sched_dir, "crontab.sample")
    with open(cron_path, "w", encoding="utf-8") as f:
        f.write("\n".join(cron_lines) + "\n")
    generated.append(cron_path)

    for acct in accounts:
        aid = acct["account_id"]
        plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.wechat-ops.{aid}.flush</string>
  <key>ProgramArguments</key>
  <array>
    <string>{python_bin}</string>
    <string>-m</string>
    <string>wechat_ops_mcp</string>
    <string>flush</string>
    <string>--account</string>
    <string>{aid}</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>WECHAT_OPS_HOME</key><string>{paths.home_dir}</string>
  </dict>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>9</integer>
    <key>Minute</key><integer>30</integer>
  </dict>
</dict>
</plist>
"""
        plist_path = os.path.join(sched_dir, f"launchd_{aid}.plist.sample")
        with open(plist_path, "w", encoding="utf-8") as f:
            f.write(plist)
        generated.append(plist_path)

    relay_token = "REPLACE_WITH_" + secrets.token_hex(12)
    relay_conf = f"""# Minimal stateless fixed-IP reverse proxy for api.weixin.qq.com.
# Access logs MUST stay off so appsecret/access_token are never written to disk.
server {{
    listen 443 ssl;
    server_name wx-relay.example.com;

    ssl_certificate     /etc/letsencrypt/live/wx-relay.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/wx-relay.example.com/privkey.pem;

    access_log off;
    error_log  /var/log/nginx/wx-relay.error.log warn;

    client_max_body_size 15m;

    location /cgi-bin/ {{
        if ($http_x_relay_token != "{relay_token}") {{
            return 403;
        }}
        proxy_pass https://api.weixin.qq.com;
        proxy_ssl_server_name on;
        proxy_set_header Host api.weixin.qq.com;
        proxy_set_header X-Relay-Token "";
        proxy_read_timeout 60s;
        proxy_send_timeout 60s;
    }}

    location / {{
        return 404;
    }}
}}
"""
    relay_path = os.path.join(sched_dir, "nginx-wx-relay.conf")
    with open(relay_path, "w", encoding="utf-8") as f:
        f.write(relay_conf)
    generated.append(relay_path)

    # 5. Summary index
    summary_lines = [
        "# 已编译的自动化发布流产物",
        "",
        f"- 账号数量：{len(accounts)}",
        f"- 目标宿主原型：{', '.join(target_archetypes)}",
        f"- 远程基础地址：`{resolved_base}`",
        f"- 当前部署档位：`{gcfg.get('infra_tier', 'L1_local_direct')}`",
        "",
        "## 文件清单",
        "",
    ]
    for p in generated:
        rel = os.path.relpath(p, wf_dir)
        summary_lines.append(f"- `{rel}`")
    summary_path = os.path.join(wf_dir, "SUMMARY.md")
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write("\n".join(summary_lines) + "\n")
    generated.append(summary_path)

    return {"workflows_dir": wf_dir, "files": generated, "accounts": [a["account_id"] for a in accounts], "archetypes": target_archetypes}
