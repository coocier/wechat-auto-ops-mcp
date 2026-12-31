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
from .wechat_client import WeChatClient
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
            ("L3_cloud_direct", "L3 固定 IP 云服务器直连（适合 Gemini 等需要公网 HTTPS 的 7x24 云端助理）"),
            ("L3_relay", "L3 本地 MCP + 云服务器无状态 relay 中转"),
        ],
        default_idx=2,
    )
    gcfg["infra_tier"] = tier

    if tier == "L2_proxy":
        gcfg["wechat_proxy_url"] = _ask("请输入静态代理地址（如 http://user:pass@ip:port）", gcfg.get("wechat_proxy_url", ""))
    elif tier == "L3_relay":
        gcfg["wechat_api_base"] = _ask("请输入中转服务地址（如 https://wx-relay.example.com）", gcfg.get("wechat_api_base", ""))

    arch_raw = _ask(
        "目标 AI 宿主原型（可多选逗号分隔：muse / gemini / local_agent）",
        ",".join(gcfg.get("host_archetypes") or ["muse"]),
    )
    archetypes = [a.strip() for a in arch_raw.split(",") if a.strip() in VALID_HOST_ARCHETYPES]
    gcfg["host_archetypes"] = archetypes or ["muse"]

    if "gemini" in gcfg["host_archetypes"] or tier == "L3_cloud_direct":
        gcfg["base_url"] = _ask(
            "远程 MCP 对外 HTTPS 域名（Gemini 等纯云端沙盒必填；仅用 Muse 云主机 --stdio 直装可留空）",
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

        if tier != "L0_local_export":
            appid = _ask(f"请输入【{name}】的 WeChat AppID（留空稍后录入）", "")
            if appid:
                secret = getpass.getpass(f"请输入【{name}】的 WeChat AppSecret（隐藏输入）: ").strip()
                if secret:
                    sec_data["accounts"][aid] = {"appid": appid, "secret": secret}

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

    p_wf = sub.add_parser("export-workflows", help="Compile Archetype A/B/C workflow bundles")
    p_wf.add_argument("--base-url", default="")
    p_wf.add_argument("--archetypes", default="")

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
        "rules": _cmd_rules,
    }
    code = handlers[args.command](args, paths)
    sys.exit(code or 0)
