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
            "## 图片通道与微信白名单说明",
            "",
            "- **图片通道**：Muse 云主机内原生生成的图片可直接传本地磁盘路径（`file://` 或绝对路径），像素 0 字节经过大模型上下文，不会触发 Base64 长度限制。",
            "- **微信 IP 白名单（`40164`）**：若云主机出口 IP 固定，直接加入微信后台白名单即可；若不固定，按需配合 L1 Outbox、L2 静态代理（`WECHAT_PROXY_URL`）或 L3 无状态 `nginx-wx-relay.conf`。",
        ]
    )
    muse_guide_path = os.path.join(clients_dir, "muse-cloud-host.md")
    with open(muse_guide_path, "w", encoding="utf-8") as f:
        f.write("\n".join(muse_lines) + "\n")
    generated.append(muse_guide_path)

    # 3. Remote locked endpoints guide (for HTTPS-connected Archetype B, or optional self-hosted HTTP)
    ep_lines = [
        "# 远程 HTTPS MCP 连接器清单（防串号锁死端点）",
        "",
        "> 主要面向 **Gemini 定时任务 / ChatGPT / Claude Web** 等纯云端隔离沙盒（必须有公网 HTTPS 域名）。",
        "> **Muse 用户注意**：Muse 自带云主机，直接按 `muse-cloud-host.md` 通过 `--stdio` 本地安装即可，**无需 HTTPS 域名**；只有主动把服务托管在独立 VPS 时才需要以下 URL。",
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
            "- **原型 A（Muse 云主机直装）**：无需 HTTPS 域名，优先按 `clients/muse-cloud-host.md` 直接发 GitHub 仓库在云主机内跑 `--stdio --account <id>`；若自建 VPS 远程接入，再填上方 `/mcp/<account_id>`。",
            "- **原型 B（Gemini 定时任务 / ChatGPT / Claude Web 等纯云端沙盒）**：",
            "  - **必须提供公网 HTTPS 域名**；Nginx 反代务必保持 `proxy_request_buffering off;`（本服务已内置完整 `Transfer-Encoding: chunked` 解码）。",
            "  - **禁止把大图转成 Base64 塞进对话参数**：请在 `config.json` 启用服务端 `generate_image`，让 AI 通过 `asset://` 短句柄传图。",
            "- **仅针对纯云端沙盒（Gemini/ChatGPT/Claude Web）的无 VPS 临时尝鲜**：本地运行 `wechat-ops serve --host 127.0.0.1 --port 18787` 后，可用 `cloudflared tunnel --url http://127.0.0.1:18787` 暴露临时 HTTPS 域名接入测试。",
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
