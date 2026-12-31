"""Unified `wechat-ops` CLI: init, apply, set-secret, add-account, serve, doctor, flush, rules."""
import argparse
import getpass
import json
import os
import sys

from . import __version__
from .account_store import AccountStore, validate_account_id
from .config_template import (
    ConfigValidationError,
    DEFAULT_CONFIG_FILENAME,
    apply_config_file,
    init_config_workspace,
)
from .doctor import format_doctor_report, run_doctor
from .mcp_server import create_http_server, run_stdio
from .paths import VALID_HOST_ARCHETYPES, WorkspacePaths
from .rule_manager import RuleManager
from .wechat_client import WeChatClient, WeChatIPWhitelistError
from .workflow_compiler import compile_workflows


def _print_init_result(res):
    print(f"=== wechat-auto-ops-mcp v{__version__} 配置模板已就绪 ===")
    cfg_label = {"created": "已生成", "overwritten": "已覆盖", "exists": "已存在（未覆盖）"}[res["config_action"]]
    sec_label = {"created": "已生成（0600）", "exists": "已存在（未覆盖）"}[res["secrets_action"]]
    print(f"- 配置文件（{cfg_label}）：{res['config_path']}")
    print(f"- 密钥模板（{sec_label}）：{res['secrets_path']}")
    print("\n下一步（可随时中断保存，全部填完后再应用）：")
    print(f"  1. 打开并编辑配置文件：{res['config_path']}")
    print("     （每个字段都写明了是否必填、全部候选项与示例）")
    print("  2. 如需直推微信草稿箱或使用服务端生图，安全录入密钥（不经过 AI 对话）：")
    print("     wechat-ops set-secret --account <account_id>")
    print("  3. 一次校验并生效（L0 无服务器模式可加 --offline）：")
    print(f"     wechat-ops apply {res['config_path']} --offline")


def _cmd_init(args, paths):
    res = init_config_workspace(paths, output_path=args.output, force=args.force)
    _print_init_result(res)
    return 0


def _cmd_apply(args, paths):
    cfg_path = args.config_file or os.path.join(paths.home_dir, DEFAULT_CONFIG_FILENAME)
    try:
        res = apply_config_file(cfg_path, paths, dry_run=args.dry_run, offline=args.offline)
    except ConfigValidationError as exc:
        print(f"配置校验失败（共 {len(exc.errors)} 处问题，请一次改完后重试）：", file=sys.stderr)
        for err in exc.errors:
            print(f"  [ERROR] {err}", file=sys.stderr)
        for warn in exc.warnings:
            print(f"  [WARN]  {warn}", file=sys.stderr)
        return 1
    except (FileNotFoundError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    if res["dry_run"]:
        print(f"=== dry-run 预览（未写入磁盘）：{res['config_path']} ===")
        print(f"- infra_tier: {res['global_config']['infra_tier']}")
        print(f"- host_archetypes: {', '.join(res['global_config']['host_archetypes'])}")
        for acct in res["accounts"]:
            print(f"- [{acct['action']}] {acct['account_id']}（{acct['name']}）")
        for warn in res["warnings"]:
            print(f"[WARN] {warn}")
        print("\n校验通过。移除 `--dry-run` 后执行即可生效。")
        return 0

    print(f"=== 已应用配置：{res['config_path']} ===")
    for acct in res["accounts"]:
        act_cn = "已创建" if acct["action"] == "created" else "已更新"
        print(f"- {act_cn}账号：{acct['account_id']}（{acct['name']}） -> {acct['path']}")
    for warn in res["warnings"]:
        print(f"[WARN] {warn}")
    print(f"- 已编译 {len(res['workflows']['files'])} 份平台配置与提示词：{res['workflows']['workflows_dir']}")
    print("\n" + format_doctor_report(res["doctor"]))
    return 0 if res["doctor"]["ok"] else 1


def _cmd_set_secret(args, paths):
    paths.ensure_dirs()
    sec_data = paths.load_secrets()
    updated = []

    if args.account:
        aid = validate_account_id(args.account)
        cur = dict(sec_data["accounts"].get(aid) or {})
        appid = args.appid if args.appid is not None else cur.get("appid", "")
        if not appid or appid.startswith("wx_REPLACE_WITH_"):
            appid = input(f"请输入【{aid}】的 WeChat AppID: ").strip()
        if not appid:
            print("错误：AppID 不能为空", file=sys.stderr)
            return 1

        if args.secret_stdin:
            secret = sys.stdin.readline().strip()
        else:
            secret = getpass.getpass(f"请输入【{aid}】的 WeChat AppSecret（隐藏输入）: ").strip()
        if not secret:
            secret = cur.get("secret", "")
        if not secret:
            print("错误：AppSecret 不能为空", file=sys.stderr)
            return 1

        entry = dict(cur)
        entry["appid"] = appid
        entry["secret"] = secret
        if args.relay_token is not None:
            entry["relay_token"] = args.relay_token
        sec_data["accounts"][aid] = entry
        updated.append(f"公众号凭证({aid})")

    if args.image_provider:
        pname = args.image_provider.strip()
        if not pname:
            print("错误：--image-provider 不能为空", file=sys.stderr)
            return 1
        if args.secret_stdin and not args.account:
            api_key = sys.stdin.readline().strip()
        else:
            api_key = getpass.getpass(f"请输入生图 Provider【{pname}】的 API Key（隐藏输入）: ").strip()
        if not api_key:
            print("错误：API Key 不能为空", file=sys.stderr)
            return 1
        sec_data["image_providers"][pname] = {"api_key": api_key}
        updated.append(f"生图Key({pname})")

    if not updated:
        print("请指定 `--account <account_id>` 或 `--image-provider <provider_name>`", file=sys.stderr)
        return 1

    paths.save_secrets(sec_data)
    print(f"已安全写入 0600 凭证文件（{paths.secrets_file}）：{', '.join(updated)}")
    return 0


def _cmd_setup(args, paths):
    """Non-blocking compatibility entrypoint pointing users to the template-first flow."""
    if args.config:
        ns = argparse.Namespace(config_file=args.config, dry_run=args.dry_run, offline=args.offline)
        return _cmd_apply(ns, paths)
    print("提示：`wechat-ops setup` 已从命令行逐步问答升级为「脱敏配置模板 + 一次校验生效」。")
    res = init_config_workspace(paths, output_path=args.output, force=args.force)
    _print_init_result(res)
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

    p_init = sub.add_parser("init", help="Generate desensitized YAML config template and 0600 secrets template")
    p_init.add_argument("--output", default=None, help="Custom output path for wechat-ops.yaml")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing config template (never overwrites secrets)")

    p_apply = sub.add_parser("apply", help="Validate and idempotently apply wechat-ops.yaml")
    p_apply.add_argument("config_file", nargs="?", default=None, help="Path to wechat-ops.yaml (default: $WECHAT_OPS_HOME/wechat-ops.yaml)")
    p_apply.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing disk")
    p_apply.add_argument("--offline", action="store_true", help="Skip online IP/WeChat probes after applying")

    p_sec = sub.add_parser("set-secret", help="Safely write a WeChat or image-provider secret into 0600 storage")
    p_sec.add_argument("--account", default=None, help="Target account_id")
    p_sec.add_argument("--appid", default=None, help="WeChat AppID")
    p_sec.add_argument("--relay-token", default=None, help="Optional L3_relay X-Relay-Token")
    p_sec.add_argument("--image-provider", default=None, help="Image provider alias matching config.json")
    p_sec.add_argument("--secret-stdin", action="store_true", help="Read secret/api_key from stdin (for non-interactive automation)")

    p_setup = sub.add_parser("setup", help="Compatibility alias: init template or apply --config")
    p_setup.add_argument("--config", default=None, help="Apply an existing config file directly")
    p_setup.add_argument("--output", default=None, help="Custom output path when generating template")
    p_setup.add_argument("--force", action="store_true", help="Overwrite existing template")
    p_setup.add_argument("--dry-run", action="store_true", help="Preview only when used with --config")
    p_setup.add_argument("--offline", action="store_true", help="Skip online probes when used with --config")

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

    p_wf = sub.add_parser("export-workflows", help="Compile workflow bundles for configured host archetypes")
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
        "init": _cmd_init,
        "apply": _cmd_apply,
        "set-secret": _cmd_set_secret,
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
