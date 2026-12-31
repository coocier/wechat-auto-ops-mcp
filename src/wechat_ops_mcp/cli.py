"""Unified core `wechat-ops` CLI: init, apply, set-secret, add-account, serve, doctor, flush, remote-push, rules."""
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
from .mcp_server import run_stdio
from .paths import WorkspacePaths
from .rule_manager import RuleManager
from .wechat_client import WeChatClient, WeChatIPWhitelistError


def _print_init_result(res):
    print(f"=== wechat-auto-ops-mcp v{__version__} 配置模板已就绪 ===")
    cfg_label = {"created": "已生成", "overwritten": "已覆盖", "exists": "已存在（未覆盖）"}[res["config_action"]]
    sec_label = {"created": "已生成（0600）", "exists": "已存在（未覆盖）"}[res["secrets_action"]]
    print(f"- 配置文件（{cfg_label}）：{res['config_path']}")
    print(f"- 密钥模板（{sec_label}）：{res['secrets_path']}")
    print("\n下一步（可随时中断保存，全部填完后再应用）：")
    print(f"  1. 打开并编辑配置文件：{res['config_path']}")
    print("     （每个字段都写明了是否必填、全部候选项与示例）")
    print("  2. 如使用 direct 模式直推微信或启用服务端生图，安全录入密钥（不经过 AI 对话）：")
    print("     wechat-ops set-secret --account <account_id>")
    print("  3. 一次校验并生效（local_export 或无外网可加 --offline）：")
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
        print(f"- delivery_mode: {res['global_config']['delivery_mode']}")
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
    run_stdio(bound_account=args.account, paths=paths)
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


def main(argv=None):
    parser = argparse.ArgumentParser(prog="wechat-ops", description="Core stdio WeChat Ops MCP CLI")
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
    p_sec.add_argument("--relay-token", default=None, help="Optional X-Relay-Token when using custom wechat_api_base relay")
    p_sec.add_argument("--image-provider", default=None, help="Image provider alias matching config.json")
    p_sec.add_argument("--secret-stdin", action="store_true", help="Read secret/api_key from stdin (for non-interactive automation)")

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

    p_srv = sub.add_parser("serve", help="Start MCP server over stdio JSON-RPC")
    p_srv.add_argument("--stdio", action="store_true", help="Compatibility flag (stdio is the default and only transport)")
    p_srv.add_argument("--account", default=None, help="Lock session to a single account_id")

    p_doc = sub.add_parser("doctor", help="Run 5-point health check and optional rule audit")
    p_doc.add_argument("--offline", action="store_true")
    p_doc.add_argument("--rules", action="store_true")
    p_doc.add_argument("--account", default=None)

    p_fl = sub.add_parser("flush", help="Idempotently retry pending_ip/failed Outbox jobs")
    p_fl.add_argument("--account", default=None)
    p_fl.add_argument("--job-id", default=None)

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
        "add-account": _cmd_add_account,
        "serve": _cmd_serve,
        "doctor": _cmd_doctor,
        "flush": _cmd_flush,
        "remote-push": _cmd_remote_push,
        "rules": _cmd_rules,
    }
    code = handlers[args.command](args, paths)
    sys.exit(code or 0)
