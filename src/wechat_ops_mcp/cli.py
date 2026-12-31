"""Unified `wechat-ops` CLI: setup, add-account, serve, doctor, flush, export-workflows, rules."""
import argparse
import getpass
import json
import os
import re
import sys

from . import __version__
from .account_store import AccountStore, validate_account_id
from .doctor import format_doctor_report, run_doctor
from .mcp_server import create_http_server, run_stdio
from .paths import (
    VALID_HOST_ARCHETYPES,
    VALID_INFRA_TIERS,
    WorkspacePaths,
)
from .presets import list_presets
from .rule_manager import RuleManager
from .wechat_client import WeChatClient, WeChatIPWhitelistError
from .workflow_compiler import compile_workflows


def _slugify(name):
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", (name or "").lower()).strip("-_")
    return cleaned or "account-1"


def _ask(prompt, default=""):
    suffix = f" [{default}]" if default else ""
    try:
        val = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        return default
    return val if val else default


def _ask_choice(prompt, options, default_idx=1):
    print(f"\n{prompt}")
    for idx, (key, label) in enumerate(options, 1):
        print(f"  {idx}. {label} ({key})")
    raw = _ask("请输入编号", str(default_idx))
    try:
        i = int(raw)
        if 1 <= i <= len(options):
            return options[i - 1][0]
    except ValueError:
        for key, _ in options:
            if raw == key:
                return key
    return options[default_idx - 1][0]


def _cmd_setup(args, paths):
    paths.ensure_dirs()
    store = AccountStore(paths=paths)
    gcfg = paths.load_global_config()
    sec_data = paths.load_secrets()

    print(f"=== wechat-auto-ops-mcp v{__version__} 交互式初始化向导 ===")
    print(f"数据目录：{paths.home_dir}（与代码仓库分离，升级不丢配置）")

    # Step 1: Infra tier & host archetypes & optional image_gen
    tier = _ask_choice(
        "第 1 步：你手头有固定 IP 的云服务器吗？选择部署档位：",
        [
            ("L0_local_export", "L0 免 API 成品包模式（0 服务器，自动写稿/生图并导出本地成品包）"),
            ("L1_local_direct", "L1 本机直连 + Outbox 抗断连（0 服务器，家宽 IP 偶变自动暂存不丢稿）"),
            ("L2_proxy", "L2 本机 + 静态出口代理（0 运维，白名单固定不变）"),
            ("L3_ssh_bridge", "L3 SSH 桥接自有固定 IP 云服务器（推荐 Muse 云主机，免域名/免 Nginx/AppSecret 不进 Muse）"),
            ("L3_cloud_direct", "L3 固定 IP 云服务器直连（适合 Gemini 定时任务等需要公网 HTTPS 的 7x24 云端沙盒）"),
            ("L3_relay", "L3 本地 MCP + 云服务器无状态 Nginx relay 中转"),
        ],
        default_idx=2,
    )
    gcfg["infra_tier"] = tier

    if tier == "L2_proxy":
        gcfg["wechat_proxy_url"] = _ask("请输入静态代理地址（如 http://user:pass@ip:port）", gcfg.get("wechat_proxy_url", ""))
    elif tier == "L3_ssh_bridge":
        sb = dict(gcfg.get("ssh_bridge") or {})
        sb["host"] = _ask("请输入自有固定 IP 云服务器地址（IP 或域名）", sb.get("host", ""))
        sb["user"] = _ask("SSH 用户名", sb.get("user", "root"))
        port_raw = _ask("SSH 端口", str(sb.get("port", 22)))
        sb["port"] = int(port_raw) if port_raw.isdigit() else 22
        sb["key_path"] = _ask("SSH 私钥路径（留空使用默认 ~/.ssh/）", sb.get("key_path", ""))
        gcfg["ssh_bridge"] = sb
        print("提示：请确保已在固定 IP 服务器上存放 0600 权限的 secrets/mcp_accounts.json，并将该服务器 IP 加入微信白名单。")
    elif tier == "L3_relay":
        gcfg["wechat_api_base"] = _ask("请输入中转服务地址（如 https://wx-relay.example.com）", gcfg.get("wechat_api_base", ""))

    arch_raw = _ask(
        "目标运行拓扑/宿主（可多选逗号分隔）\n"
        "  [拓扑1-同机直连，免HTTPS域名] muse(云主机直装) / computer_use(Gemini本机授权) / local_agent(本地IDE/Agent)\n"
        "  [拓扑2-纯云端沙盒，需HTTPS域名] cloud_remote / gemini(未开Computer Use的网页定时任务)",
        ",".join(gcfg.get("host_archetypes") or ["muse"]),
    )
    archetypes = [a.strip() for a in arch_raw.split(",") if a.strip() in VALID_HOST_ARCHETYPES]
    gcfg["host_archetypes"] = archetypes or ["muse"]

    if any(a in ("cloud_remote", "gemini") for a in gcfg["host_archetypes"]) or tier == "L3_cloud_direct":
        gcfg["base_url"] = _ask(
            "远程 MCP 对外 HTTPS 域名（仅拓扑2纯云端沙盒必填；Muse 云主机 / Gemini Computer Use / 本地 Agent 可留空）",
            gcfg.get("base_url", ""),
        )

    enable_ig = _ask("是否启用服务端 generate_image（推荐 Gemini 网页端/纯云端沙盒用户，彻底避免 Base64 超限）？(y/N)", "n").lower()
    if enable_ig in ("y", "yes"):
        prov_type = _ask_choice(
            "选择生图 API 适配器：",
            [
                ("openai_compat", "OpenAI Images 兼容接口（含各类中转/聚合）"),
                ("gemini", "Google Gemini / Imagen 官方 REST API"),
            ],
            default_idx=1,
        )
        default_base = "https://api.openai.com/v1" if prov_type == "openai_compat" else "https://generativelanguage.googleapis.com"
        default_model = "gpt-image-1" if prov_type == "openai_compat" else "gemini-2.5-flash-image"
        prov_name = _ask("Provider 别名", "openai" if prov_type == "openai_compat" else "gemini")
        base_url = _ask("API Base URL", default_base)
        model = _ask("模型名", default_model)
        gcfg["image_gen"] = {
            "enabled": True,
            "default_provider": prov_name,
            "providers": {prov_name: {"type": prov_type, "base_url": base_url, "model": model}},
        }
        api_key = getpass.getpass(f"请输入 {prov_name} API Key（隐藏输入，直接回车可稍后填）: ").strip()
        if api_key:
            sec_data["image_providers"][prov_name] = {"api_key": api_key}

    paths.save_global_config(gcfg)

    # Step 2-5: Loop for N accounts
    count_str = _ask("\n第 2 步：你打算配置几个公众号？", "1")
    try:
        num_accounts = max(1, min(int(count_str), 20))
    except ValueError:
        num_accounts = 1

    preset_opts = [(p["id"], f"{p['name']} - {p['summary']}") for p in list_presets()]
    default_img_policy = "server_generate" if gcfg["image_gen"].get("enabled") else (
        "local_file" if gcfg["host_archetypes"] == ["local_agent"] else "host_native"
    )

    for idx in range(1, num_accounts + 1):
        print(f"\n--- 配置第 {idx}/{num_accounts} 个公众号 ---")
        name = _ask("公众号显示名称", f"示例公众号{idx}")
        aid_raw = _ask("account_id（小写英文/数字/-/_）", _slugify(name) if name.isascii() else f"account-{idx}")
        aid = validate_account_id(aid_raw)
        preset_id = _ask_choice("选择行业预设包：", preset_opts, default_idx=1)
        desc = _ask("公众号一句话简介（留空使用预设默认）", "")
        audience = _ask("目标读者（留空使用预设默认）", "")
        forbidden = _ask("明确不写的话题/红线（留空使用预设默认）", "")

        modes_raw = _ask("内容形态（tietu / article / tietu,article）", "tietu,article")
        persona = _ask("语气人设（留空使用预设默认）", "")
        img_policy = _ask_choice(
            "配图/生图策略：",
            [
                ("host_native", "宿主内置生图（Muse 云主机 --stdio 直装可直传磁盘路径，远程 HTTP 优先直链）"),
                ("server_generate", "服务端 generate_image → asset://（推荐纯云端沙盒）"),
                ("local_file", "本地路径直读（仅限 --stdio 本地工具）"),
                ("manual_photo", "人工实拍/自有图库"),
            ],
            default_idx=["host_native", "server_generate", "local_file", "manual_photo"].index(default_img_policy) + 1,
        )

        custom_sources = _ask("自定义信源（逗号分隔URL/名称，留空保留预设推荐信源）", "")
        regions_raw = _ask("重点关注地域（可选，逗号分隔，如 成都,川西）", "")
        sched = _ask_choice(
            "发布节奏：",
            [("shifts", "固定早晚班次"), ("weekly", "周更模式"), ("adhoc", "按需触发")],
            default_idx=1,
        )
        collections_raw = _ask("固定合集名（可选，逗号分隔）", "")

        cfg = {
            "account_id": aid,
            "name": name,
            "preset": preset_id,
            "description": desc,
            "audience": audience,
            "forbidden_topics": forbidden,
            "content_modes": [m.strip() for m in modes_raw.split(",") if m.strip()],
            "persona": persona,
            "image_policy": img_policy,
            "focus_regions": [r.strip() for r in regions_raw.split(",") if r.strip()],
            "schedule_mode": sched,
            "collections": [c.strip() for c in collections_raw.split(",") if c.strip()],
            "workflow_targets": gcfg["host_archetypes"],
        }
        if custom_sources:
            cfg["sources"] = [s.strip() for s in custom_sources.split(",") if s.strip()]
        res = store.upsert_account_config(cfg)
        print(f"已{('创建' if res['action'] == 'created' else '更新')}账号档案：{res['path']}")

        if tier not in ("L0_local_export", "L3_ssh_bridge"):
            appid = _ask(f"请输入【{name}】的 WeChat AppID（留空稍后录入）", "")
            if appid:
                secret = getpass.getpass(f"请输入【{name}】的 WeChat AppSecret（隐藏输入）: ").strip()
                if secret:
                    sec_data["accounts"][aid] = {"appid": appid, "secret": secret}
        elif tier == "L3_ssh_bridge":
            print(f"已跳过本机录入：请仅在固定 IP 云服务器上为 `{aid}` 配置 AppID/AppSecret。")

    if sec_data["accounts"] or sec_data["image_providers"]:
        paths.save_secrets(sec_data)
        print(f"\n凭证已安全写入 0600 文件：{paths.secrets_file}")

    wf = compile_workflows(store, paths)
    print(f"\n已编译 {len(wf['files'])} 份自动化发布流产物到：{wf['workflows_dir']}")

    report = run_doctor(paths, offline=args.offline, check_rules=True)
    print("\n" + format_doctor_report(report))
    return 0


def _cmd_add_account(args, paths):
    store = AccountStore(paths=paths)
    cfg = {
        "account_id": args.account_id,
        "name": args.name,
        "preset": args.preset,
        "description": args.description,
        "positioning": args.positioning or args.description,
        "audience": args.audience,
        "persona": args.persona,
        "forbidden_topics": args.forbidden,
        "content_modes": [m.strip() for m in args.modes.split(",") if m.strip()],
        "schedule_mode": args.schedule,
        "image_policy": args.image_policy,
        "collections": [c.strip() for c in args.collections.split(",") if c.strip()] if args.collections else [],
        "focus_regions": [r.strip() for r in args.focus_regions.split(",") if r.strip()] if args.focus_regions else [],
    }
    if args.sources:
        cfg["sources"] = [s.strip() for s in args.sources.split(",") if s.strip()]
    res = store.upsert_account_config(cfg)
    print(json.dumps({"account_id": res["account_id"], "action": res["action"], "path": res["path"]}, ensure_ascii=False, indent=2))
    return 0


def _cmd_serve(args, paths):
    if args.stdio:
        run_stdio(bound_account=args.account, paths=paths)
        return 0
    srv = create_http_server(host=args.host, port=args.port, base_url=args.base_url or None, paths=paths)
    print(f"wechat-auto-ops MCP v{__version__} listening {args.host}:{args.port}", flush=True)
    srv.serve_forever()
    return 0


def _cmd_doctor(args, paths):
    report = run_doctor(paths, offline=args.offline, check_rules=args.rules, account_filter=args.account)
    print(format_doctor_report(report))
    return 0 if report["ok"] else 1


def _cmd_flush(args, paths):
    store = AccountStore(paths=paths)
    wx = WeChatClient(paths=paths)
    targets = [args.account] if args.account else [a["account_id"] for a in store.list_accounts()]
    all_res = {}
    for aid in targets:
        res = wx.flush_outbox(aid, store, job_id=args.job_id)
        if res:
            all_res[aid] = res
    print(json.dumps({"results": all_res}, ensure_ascii=False, indent=2))
    return 0


def _cmd_export_workflows(args, paths):
    store = AccountStore(paths=paths)
    archetypes = [a.strip() for a in args.archetypes.split(",") if a.strip()] if args.archetypes else None
    res = compile_workflows(store, paths, base_url=args.base_url or None, archetypes=archetypes)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def _cmd_rules(args, paths):
    store = AccountStore(paths=paths)
    rm = RuleManager(store)
    if args.rules_action == "show":
        print(store.get_effective_rules(args.account))
        return 0
    if args.rules_action == "history":
        print(json.dumps({"history": rm.list_history(args.account)}, ensure_ascii=False, indent=2))
        return 0
    if args.rules_action == "rollback":
        res = rm.rollback(args.account, snapshot_id=args.snapshot_id)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.rules_action == "audit":
        rep = rm.audit_rules(args.account)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["healthy"] else 1
    return 1


def _read_text_or_file(text_val, file_val, label):
    if file_val:
        with open(file_val, encoding="utf-8") as f:
            return f.read()
    if text_val is not None:
        return text_val
    raise ValueError(f"必须提供 {label} 文本或对应文件参数")


def _cmd_context(args, paths):
    store = AccountStore(paths=paths)
    aid = store.resolve_account(args.account)
    rules_md = store.get_effective_rules(aid)
    run_md = store.build_run_instructions(aid, shift=args.shift, host_archetype=args.archetype)
    log_tail = "\n".join(store.read_account_file(aid, os.path.join("logs", "daily_log.md")).strip().splitlines()[-15:])
    print(f"{run_md}\n\n---\n\n{rules_md}\n\n---\n\n## 防重复日志最近记录（末尾15行）\n\n{log_tail}")
    return 0


def _cmd_check(args, paths):
    store = AccountStore(paths=paths)
    wx = WeChatClient(paths=paths)
    aid = store.resolve_account(args.account)
    meta = store.get_account_meta(aid)
    print(wx.check_account(aid, meta.get("name", aid)))
    return 0


def _cmd_drafts(args, paths):
    store = AccountStore(paths=paths)
    wx = WeChatClient(paths=paths)
    aid = store.resolve_account(args.account)
    meta = store.get_account_meta(aid)
    print(wx.list_drafts(aid, meta.get("name", aid), offset=args.offset, count=args.count))
    return 0


def _cmd_push_tietu(args, paths):
    store = AccountStore(paths=paths)
    wx = WeChatClient(paths=paths)
    aid = store.resolve_account(args.account)
    meta = store.get_account_meta(aid)
    content = _read_text_or_file(args.content, args.content_file, "--content / --content-file")
    payload = {"title": args.title, "content": content, "author": args.author or ""}
    if len(args.image) == 1:
        payload["image_base64"] = args.image[0]
    else:
        payload["images"] = list(args.image)
    msg = wx.push_tietu(aid, meta, payload, allow_local_files=True, export_only=args.export_only)
    print(msg)
    return 0


def _cmd_push_article(args, paths):
    store = AccountStore(paths=paths)
    wx = WeChatClient(paths=paths)
    aid = store.resolve_account(args.account)
    meta = store.get_account_meta(aid)
    content_html = _read_text_or_file(args.html, args.html_file, "--html / --html-file")
    payload = {
        "title": args.title,
        "author": args.author or "",
        "digest": args.digest or "",
        "content_html": content_html,
        "cover_base64": args.cover,
        "images": list(args.image or []),
        "content_source_url": args.source_url or "",
    }
    msg = wx.push_article(aid, meta, payload, allow_local_files=True, export_only=args.export_only)
    print(msg)
    return 0


def _cmd_remote_push(args, paths):
    """Receiver invoked over SSH on user's fixed-IP VPS (never recurses into SSH bridge)."""
    try:
        req = json.load(sys.stdin)
        action = str(req.get("action") or "").strip()
        aid = validate_account_id(req.get("account_id", ""))
        account_name = str(req.get("account_name") or aid)
        meta = req.get("meta") if isinstance(req.get("meta"), dict) else {"account_id": aid, "name": account_name}
        rargs = req.get("args") if isinstance(req.get("args"), dict) else {}
        wx = WeChatClient(paths=paths, force_direct=True)
        if action == "check":
            msg = wx.check_account(aid, account_name)
        elif action == "list_drafts":
            msg = wx.list_drafts(aid, account_name, offset=rargs.get("offset", 0), count=rargs.get("count", 20))
        elif action == "push_tietu":
            msg = wx.push_tietu(aid, meta, rargs, allow_local_files=False, export_only=False)
        elif action == "push_article":
            msg = wx.push_article(aid, meta, rargs, allow_local_files=False, export_only=False)
        else:
            raise ValueError(f"未知 remote-push action: {action}")
        print(json.dumps({"ok": True, "message": msg}, ensure_ascii=False))
        return 0
    except WeChatIPWhitelistError as exc:
        print(json.dumps({"ok": False, "errcode": 40164, "detected_ip": exc.detected_ip, "error": str(exc)}, ensure_ascii=False))
        return 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


def _cmd_log(args, paths):
    store = AccountStore(paths=paths)
    aid = store.resolve_account(args.account)
    log_map = {
        "daily": "daily_log.md",
        "analysis": "analysis_log.md",
        "topic_pool": "topic_pool.md",
        "pending": "pending.md",
    }
    text = _read_text_or_file(args.text, args.text_file, "--text / --text-file")
    print(store.append_account_log(aid, log_map[args.log_kind], text))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="wechat-ops", description="Open-source multi-account WeChat Ops MCP CLI")
    parser.add_argument("--home", default=None, help="Override WECHAT_OPS_HOME directory")
    sub = parser.add_subparsers(dest="command", required=True)

    p_setup = sub.add_parser("setup", help="5-step interactive onboarding wizard")
    p_setup.add_argument("--offline", action="store_true", help="Skip online IP/WeChat probes at end")

    p_add = sub.add_parser("add-account", help="Create or update an account non-interactively")
    p_add.add_argument("account_id")
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--preset", default="general")
    p_add.add_argument("--description", default="")
    p_add.add_argument("--positioning", default="")
    p_add.add_argument("--audience", default="")
    p_add.add_argument("--persona", default="")
    p_add.add_argument("--forbidden", default="")
    p_add.add_argument("--modes", default="tietu")
    p_add.add_argument("--schedule", default="adhoc", choices=["shifts", "weekly", "adhoc"])
    p_add.add_argument("--image-policy", default="host_native", choices=["host_native", "server_generate", "local_file", "manual_photo"])
    p_add.add_argument("--sources", default="")
    p_add.add_argument("--focus-regions", default="")
    p_add.add_argument("--collections", default="")

    p_srv = sub.add_parser("serve", help="Start MCP server (--stdio or HTTP)")
    p_srv.add_argument("--stdio", action="store_true")
    p_srv.add_argument("--account", default=None)
    p_srv.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"))
    p_srv.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "18787")))
    p_srv.add_argument("--base-url", default=os.environ.get("MCP_BASE_URL", ""))

    p_doc = sub.add_parser("doctor", help="Run 6-point health check and optional rule audit")
    p_doc.add_argument("--offline", action="store_true")
    p_doc.add_argument("--rules", action="store_true")
    p_doc.add_argument("--account", default=None)

    p_fl = sub.add_parser("flush", help="Idempotently retry pending_ip/failed Outbox jobs")
    p_fl.add_argument("--account", default=None)
    p_fl.add_argument("--job-id", default=None)

    p_wf = sub.add_parser("export-workflows", help="Compile workflow bundles for both topologies")
    p_wf.add_argument("--base-url", default="")
    p_wf.add_argument("--archetypes", default="")

    # Deterministic 1-line CLI operational commands (designed for Gemini Computer Use / local shells)
    p_ctx = sub.add_parser("context", help="Print run instructions, effective rules & recent daily log")
    p_ctx.add_argument("account")
    p_ctx.add_argument("--shift", default=None)
    p_ctx.add_argument("--archetype", default="computer_use", choices=list(VALID_HOST_ARCHETYPES))

    p_chk = sub.add_parser("check", help="Read-only check WeChat draft API connectivity")
    p_chk.add_argument("account")

    p_dr = sub.add_parser("drafts", help="List existing drafts in WeChat draft box (read-only)")
    p_dr.add_argument("account")
    p_dr.add_argument("--offset", type=int, default=0)
    p_dr.add_argument("--count", type=int, default=20)

    p_pt = sub.add_parser("push-tietu", help="Push newspic draft using local disk image path (0 Base64)")
    p_pt.add_argument("account")
    p_pt.add_argument("--title", required=True)
    p_pt.add_argument("--content", default=None)
    p_pt.add_argument("--content-file", default=None)
    p_pt.add_argument("--image", action="append", required=True, help="Local path, file://, asset://, or https:// (repeatable)")
    p_pt.add_argument("--author", default="")
    p_pt.add_argument("--export-only", action="store_true")

    p_pa = sub.add_parser("push-article", help="Push news article draft using local disk image path (0 Base64)")
    p_pa.add_argument("account")
    p_pa.add_argument("--title", required=True)
    p_pa.add_argument("--html", default=None)
    p_pa.add_argument("--html-file", default=None)
    p_pa.add_argument("--cover", required=True, help="Cover image path / file:// / asset:// / https://")
    p_pa.add_argument("--image", action="append", default=[], help="Inline image matching {{img1}}..{{imgN}} (repeatable)")
    p_pa.add_argument("--digest", default="")
    p_pa.add_argument("--author", default="")
    p_pa.add_argument("--source-url", default="")
    p_pa.add_argument("--export-only", action="store_true")

    p_lg = sub.add_parser("log", help="Append an entry to an account log")
    p_lg.add_argument("account")
    p_lg.add_argument("log_kind", choices=["daily", "analysis", "topic_pool", "pending"])
    p_lg.add_argument("--text", default=None)
    p_lg.add_argument("--text-file", default=None)

    sub.add_parser("remote-push", help="Internal SSH receiver running on user's fixed-IP VPS")

    p_rules = sub.add_parser("rules", help="Inspect, audit, or rollback per-account rules")
    rsub = p_rules.add_subparsers(dest="rules_action", required=True)
    for act in ("show", "history", "audit"):
        sp = rsub.add_parser(act)
        sp.add_argument("account")
    sp_rb = rsub.add_parser("rollback")
    sp_rb.add_argument("account")
    sp_rb.add_argument("--snapshot-id", default=None)

    args = parser.parse_args(argv)
    paths = WorkspacePaths(home_dir=args.home)

    handlers = {
        "setup": _cmd_setup,
        "add-account": _cmd_add_account,
        "serve": _cmd_serve,
        "doctor": _cmd_doctor,
        "flush": _cmd_flush,
        "export-workflows": _cmd_export_workflows,
        "context": _cmd_context,
        "check": _cmd_check,
        "drafts": _cmd_drafts,
        "push-tietu": _cmd_push_tietu,
        "push-article": _cmd_push_article,
        "log": _cmd_log,
        "remote-push": _cmd_remote_push,
        "rules": _cmd_rules,
    }
    code = handlers[args.command](args, paths)
    sys.exit(code or 0)
