"""6-point health check & --rules bloat audit (stdlib only)."""
import os
import stat
import urllib.request

from .account_store import AccountStore
from .rule_manager import RuleManager
from .wechat_client import WeChatClient, WeChatIPWhitelistError, _is_placeholder_secret


def _probe_egress_ip(timeout=6):
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "curl/8.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                ip = resp.read(64).decode("utf-8", errors="replace").strip()
            if ip:
                return ip
        except Exception:
            continue
    return ""


def run_doctor(paths, offline=False, check_rules=False, account_filter=None):
    store = AccountStore(paths=paths)
    wx = WeChatClient(paths=paths)
    rm = RuleManager(store)
    gcfg = paths.load_global_config()
    tier = gcfg.get("infra_tier", "L1_local_direct")

    checks = []
    ok = True

    def add(name, status, detail):
        nonlocal ok
        if status == "FAIL":
            ok = False
        checks.append({"name": name, "status": status, "detail": detail})

    # 1. Workspace directory
    if os.path.isdir(paths.home_dir):
        add("workspace", "PASS", f"数据目录就绪：{paths.home_dir}（档位：{tier}）")
    else:
        add("workspace", "WARN", f"数据目录尚未创建：{paths.home_dir}（运行 `wechat-ops init` 生成配置模板）")

    # 2. Accounts & schema validation (0-account cold start is WARN, not FAIL)
    accounts = store.list_accounts()
    if not accounts:
        add(
            "accounts",
            "WARN",
            "当前为 0 账号冷启动状态。请运行 `wechat-ops init` 编辑 `wechat-ops.yaml` 后执行 `wechat-ops apply`（或调用 `upsert_account_config`）。",
        )
    else:
        valid_ok, _, per = store.validate_all(allow_empty=True)
        if valid_ok:
            add("accounts", "PASS", f"共 {len(accounts)} 个公众号配置通过校验：{', '.join(a['account_id'] for a in accounts)}")
        else:
            bad = {k: v["errors"] for k, v in per.items() if v["errors"]}
            add("accounts", "FAIL", f"账号校验失败：{bad}")

    # 3. Secrets file permissions (0600) and placeholder detection
    if os.path.isfile(paths.secrets_file):
        mode = stat.S_IMODE(os.stat(paths.secrets_file).st_mode)
        if mode & 0o077:
            add("secrets_perm", "WARN", f"凭证文件权限过宽（{oct(mode)}），建议执行 `chmod 600 {paths.secrets_file}`")
        else:
            placeholder_accts = []
            if tier not in ("L0_local_export", "L3_ssh_bridge") and accounts:
                try:
                    sec_accts = paths.load_secrets().get("accounts") or {}
                    targets = [a for a in accounts if not account_filter or a["account_id"] == account_filter]
                    for a in targets:
                        aid = a["account_id"]
                        raw = sec_accts.get(aid) or {}
                        if _is_placeholder_secret(raw.get("appid")) or _is_placeholder_secret(raw.get("secret")):
                            placeholder_accts.append(aid)
                except Exception:
                    pass
            if placeholder_accts:
                add(
                    "secrets_perm",
                    "WARN",
                    f"凭证文件权限安全（{oct(mode)}），但以下账号仍为占位符：{', '.join(placeholder_accts)}（运行 `wechat-ops set-secret --account <id>` 录入真实凭证）",
                )
            else:
                add("secrets_perm", "PASS", f"凭证文件权限安全（{oct(mode)}）：{paths.secrets_file}")
    elif tier == "L0_local_export":
        add("secrets_perm", "PASS", "L0 免 API 模式无需微信凭证文件")
    elif tier == "L3_ssh_bridge":
        sb_host = str((gcfg.get("ssh_bridge") or {}).get("host") or "").strip()
        if sb_host:
            add("secrets_perm", "PASS", f"L3_ssh_bridge 模式：微信 AppSecret 仅存放在固定 IP 服务器 `{sb_host}`，本机/Muse 无需存放密钥")
        else:
            add("secrets_perm", "WARN", "L3_ssh_bridge 模式尚未配置 ssh_bridge.host")
    else:
        add("secrets_perm", "WARN", f"尚未创建凭证文件：{paths.secrets_file}（L1-L3 模式请运行 `wechat-ops set-secret --account <id>` 或访问 `/setup/secrets` 录入）")

    # 4. Egress IP probe
    if offline:
        add("egress_ip", "SKIP", "offline 模式已跳过公网出口 IP 探测")
    elif tier == "L0_local_export":
        add("egress_ip", "PASS", "L0 免 API 模式无需白名单 IP")
    elif tier == "L3_ssh_bridge":
        sb_host = str((gcfg.get("ssh_bridge") or {}).get("host") or "").strip()
        add("egress_ip", "PASS", f"L3_ssh_bridge 模式：微信请求出口 IP 来自自有固定 IP 服务器 `{sb_host or '未填'}`")
    else:
        ip = _probe_egress_ip()
        if ip:
            add("egress_ip", "PASS", f"当前公网出口 IP：{ip}（如遇 40164 请将此 IP 加入公众号 IP 白名单）")
        else:
            add("egress_ip", "WARN", "未能探测到公网出口 IP（离线或网络受限）")

    # 5. WeChat draft/count connectivity
    if offline or tier == "L0_local_export" or not accounts:
        add("wechat_api", "SKIP", "当前无需或已跳过微信接口实测")
    else:
        targets = [a for a in accounts if not account_filter or a["account_id"] == account_filter]
        for a in targets:
            aid = a["account_id"]
            if not wx.has_credentials(aid):
                add(f"wechat_api:{aid}", "WARN", f"账号 {aid} 缺少 appid/secret，跳过接口实测")
                continue
            try:
                msg = wx.check_account(aid, a.get("name", aid))
                add(f"wechat_api:{aid}", "PASS", msg)
            except WeChatIPWhitelistError as exc:
                ip_hint = exc.detected_ip or "当前出口 IP"
                add(
                    f"wechat_api:{aid}",
                    "FAIL",
                    f"微信白名单拦截（40164）：请将 `{ip_hint}` 加入该公众号「基本配置 → IP 白名单」，然后重跑 `wechat-ops doctor`",
                )
            except Exception as exc:
                add(f"wechat_api:{aid}", "FAIL", str(exc))

    # 6. Compiled workflows
    summary_md = os.path.join(paths.workflows_dir, "SUMMARY.md")
    if accounts:
        if os.path.isfile(summary_md):
            add("workflows", "PASS", f"自动化发布流已编译：{summary_md}")
        else:
            add("workflows", "WARN", "尚未编译自动化发布流，请运行 `wechat-ops export-workflows`")
    else:
        add("workflows", "SKIP", "尚无账号，跳过工作流产物检查")

    # Optional: rule bloat audit
    if check_rules and accounts:
        targets = [a for a in accounts if not account_filter or a["account_id"] == account_filter]
        for a in targets:
            aid = a["account_id"]
            rep = rm.audit_rules(aid)
            if rep["healthy"]:
                add(f"rules:{aid}", "PASS", f"规则健康（{rep['bytes']}B，{rep['bullet_count']} 条，范例 {rep['example_count']} 组）")
            else:
                add(f"rules:{aid}", "WARN", "；".join(rep["warnings"]))

    return {"ok": ok, "tier": tier, "checks": checks}


def format_doctor_report(report):
    lines = [f"wechat-ops doctor（部署档位：{report['tier']}）", ""]
    for c in report["checks"]:
        lines.append(f"[{c['status']}] {c['name']}: {c['detail']}")
    lines.append("")
    lines.append("结论：" + ("检查通过" if report["ok"] else "存在 FAIL 项，请按上述指引修复"))
    return "\n".join(lines)
