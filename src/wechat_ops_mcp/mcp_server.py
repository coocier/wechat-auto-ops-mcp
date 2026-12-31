"""Multi-account WeChat Ops MCP Server (Streamable HTTP + OAuth 2.1 + --stdio).

Features:
- 0-account cold start with dynamic onboarding instructions
- Locked single-account endpoint: POST /mcp/<account_id>
- Full Transfer-Encoding: chunked POST decoder (Gemini Custom MCP Connector safe)
- Unified ImageRef (asset://, https://, file:// stdio-only, base64 with Shift-Left hint)
- Optional OAuth-password-gated /setup/secrets form (zero secrets in AI chat)
- MCP_READONLY_CONFIG=1 switch to lock config/rule mutation tools
"""
import argparse
import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from . import __version__
from .account_store import AccountStore, validate_account_id
from .image_gen import AssetStore, ImageGenerator
from .outbox import OutboxStore
from .paths import VALID_HOST_ARCHETYPES, WorkspacePaths, now_str
from .presets import list_presets
from .rule_manager import RuleManager
from .wechat_client import WeChatClient
from .workflow_compiler import compile_workflows

LOCK = threading.Lock()
FAIL = {}  # ip -> [count, until]
CODES = {}  # code -> dict

ACCOUNT_ID_PROP = {
    "type": "string",
    "description": "公众号 account_id（可通过 list_accounts 查看；若通过 /mcp/<account_id> 锁死端点连接则可省略，传入其他账号会被硬拦截）",
}

# (name, description, properties, required_fields, scope)
TOOL_SPECS = [
    ("list_accounts", "列出所有已配置公众号（0 账号冷启动时返回 unconfigured 引导信息）", {}, [], "global"),
    ("onboarding_status", "查看全局初始化状态：已配账号、凭证就绪情况、部署档位与下一步引导", {}, [], "global"),
    ("list_domain_presets", "列出内置行业预设包（科技/出行/通用），含推荐人设、红线与信源池", {}, [], "global"),
    (
        "get_shared_skill",
        "读取共享规范（tietu_base=贴图规范，article_base=长图文规范，ops_methodology=通用运营方法论）",
        {"name": {"type": "string", "enum": ["tietu_base", "article_base", "ops_methodology"]}},
        ["name"],
        "global",
    ),
    (
        "get_deai_skills",
        "读取去 AI 味规范全文（可选按 account_id 只读该号已启用的去 AI 味规范）",
        {"account_id": {"type": "string", "description": "可选：按该号 profile.md 的 deai_skills 过滤"}},
        [],
        "global",
    ),
    (
        "generate_image",
        "服务端生成图片并返回短句柄 asset://<id>（纯云端沙盒推荐，像素 0 字节经过大模型上下文）",
        {
            "prompt": {"type": "string", "description": "完整生图提示词"},
            "size": {"type": "string", "description": "尺寸，如 1024x1536（3:4 竖版）或 1024x1024"},
            "provider": {"type": "string", "description": "可选：指定 config.json 中配置的 provider 名称"},
        },
        ["prompt"],
        "global",
    ),
    (
        "compile_automation_workflows",
        "根据全部已建档账号编译各宿主原型（muse/computer_use/local_agent/cloud_remote/gemini）的自动化发布流产物",
        {
            "base_url": {"type": "string", "description": "可选：远程 MCP 对外 HTTPS 域名"},
            "archetypes": {
                "type": "array",
                "items": {"type": "string", "enum": list(VALID_HOST_ARCHETYPES)},
                "description": "可选：目标宿主原型列表",
            },
        },
        [],
        "global",
    ),
    (
        "list_outbox",
        "查看本地 Outbox 暂存/导出任务列表（L0 local_export 或 L1 40164 pending_ip）",
        {
            "account_id": {"type": "string", "description": "可选：按账号过滤"},
            "status": {"type": "string", "description": "可选：exported/pending_ip/failed/pushed"},
        },
        [],
        "global",
    ),
    (
        "upsert_account_config",
        "幂等创建或更新一个公众号配置（profile/manual/sources/style_overrides，绝不覆盖已有 logs/，绝不接收 AppSecret）",
        {
            "account_id": {"type": "string", "description": "小写字母/数字/-/_ 唯一标识"},
            "name": {"type": "string", "description": "公众号显示名称"},
            "preset": {"type": "string", "description": "行业预设包 ID（tech-indie / lifestyle-travel / general）"},
            "description": {"type": "string", "description": "公众号一句话简介"},
            "positioning": {"type": "string", "description": "核心定位"},
            "audience": {"type": "string", "description": "目标读者"},
            "persona": {"type": "string", "description": "语气人设"},
            "forbidden_topics": {"type": "string", "description": "明确不写的话题与红线"},
            "content_modes": {"type": "array", "items": {"type": "string", "enum": ["tietu", "article"]}},
            "schedule_mode": {"type": "string", "enum": ["shifts", "weekly", "adhoc"]},
            "image_policy": {"type": "string", "enum": ["host_native", "server_generate", "local_file", "manual_photo"]},
            "deai_skills": {"type": "array", "items": {"type": "string"}},
            "focus_regions": {"type": "array", "items": {"type": "string"}},
            "collections": {"type": "array", "items": {"type": "string"}},
            "sources": {"type": "array", "description": "信源列表（字符串或 {category,name,url,signal,freshness,note} 对象）"},
            "freshness_days": {"type": "integer"},
        },
        ["account_id", "name"],
        "global",
    ),
    ("get_account_profile", "读取指定公众号的清单文档（profile.md）", {}, [], "account"),
    (
        "get_effective_rules",
        "读取三层继承合并后的生效规则视图（profile硬参数 + style_overrides软品味 + 共享规范）",
        {"skill": {"type": "string", "enum": ["tietu_base", "article_base", "ops_methodology"]}},
        [],
        "account",
    ),
    ("get_operations_manual", "读取指定公众号的运营手册全文（manual.md）", {}, [], "account"),
    ("get_tietu_skill", "读取贴图规范并附带该号 profile 参数与 style_overrides 覆写", {}, [], "account"),
    ("get_source_rules", "读取指定公众号的信源清单与筛选规则（sources.md）", {}, [], "account"),
    ("get_daily_log", "读取指定公众号的防重复日志（logs/daily_log.md）", {}, [], "account"),
    ("get_analysis_log", "读取指定公众号的数据分析日志（logs/analysis_log.md）", {}, [], "account"),
    ("get_topic_pool", "读取指定公众号的选题池（logs/topic_pool.md）", {}, [], "account"),
    ("get_pending", "读取指定公众号的待确认清单（logs/pending.md）", {}, [], "account"),
    ("append_daily_log", "向指定公众号的防重复日志追加记录", {"text": {"type": "string"}}, ["text"], "account"),
    ("append_analysis_log", "向指定公众号的数据分析日志追加记录", {"text": {"type": "string"}}, ["text"], "account"),
    ("append_topic_pool", "向指定公众号的选题池追加记录", {"text": {"type": "string"}}, ["text"], "account"),
    ("append_pending", "向指定公众号的待确认清单追加事项", {"text": {"type": "string"}}, ["text"], "account"),
    ("get_status", "查看指定公众号状态、凭证就绪情况与防重复日志末尾15行", {}, [], "account"),
    (
        "get_run_instructions",
        "动态生成指定公众号的完整执行指令",
        {
            "shift": {"type": "string", "description": "班次键名（仅 shifts 模式生效）"},
            "host_archetype": {"type": "string", "enum": list(VALID_HOST_ARCHETYPES)},
        },
        [],
        "account",
    ),
    ("check_wechat", "只读检查指定公众号草稿箱接口是否可用（draft/count）", {}, [], "account"),
    (
        "list_wechat_drafts",
        "只读盘点指定公众号草稿箱列表（draft/batchget）",
        {"offset": {"type": "integer"}, "count": {"type": "integer"}},
        [],
        "account",
    ),
    (
        "push_wechat_tietu",
        "推送贴图（newspic）到指定公众号草稿箱（只建草稿绝不发表；L0 自动导出成品包，L1 遇 40164 自动暂存 Outbox）。图片支持 asset://、https://、本地路径（仅 --stdio）与 base64。",
        {
            "title": {"type": "string"},
            "content": {"type": "string"},
            "author": {"type": "string"},
            "image_base64": {"type": "string", "description": "单图引用（asset:// / https:// / 本地路径 / base64）"},
            "images": {"type": "array", "items": {"type": "string"}, "description": "多图引用数组"},
            "export_only": {"type": "boolean", "description": "可选：强制仅导出本地成品包"},
        },
        ["title", "content"],
        "account",
    ),
    (
        "push_wechat_article",
        "推送长图文（news）到指定公众号草稿箱（只建草稿绝不发表；L0 自动导出成品包，L1 遇 40164 自动暂存 Outbox）。",
        {
            "title": {"type": "string"},
            "author": {"type": "string"},
            "digest": {"type": "string"},
            "content_html": {"type": "string"},
            "images": {"type": "array", "items": {"type": "string"}},
            "cover_base64": {"type": "string", "description": "封面图引用（asset:// / https:// / 本地路径 / base64）"},
            "content_source_url": {"type": "string"},
            "export_only": {"type": "boolean"},
        },
        ["title", "content_html", "cover_base64"],
        "account",
    ),
    (
        "retry_outbox",
        "幂等补推指定账号 Outbox 中的 pending_ip/failed 任务（无需重跑生图与写稿）",
        {"job_id": {"type": "string", "description": "可选：指定单个 job_id"}},
        [],
        "account",
    ),
    (
        "apply_rule_update",
        "受控修改账号硬参数（profile_params）或软品味槽位（style_overrides），自动快照并写 rule_changelog.tsv",
        {
            "target": {"type": "string", "enum": ["profile_params", "style_overrides", "manual", "sources"]},
            "updates": {"description": "profile_params/style_overrides 传 JSON 对象；manual/sources 传 Markdown 字符串"},
            "reason": {"type": "string"},
            "verify_metric": {"type": "string"},
        },
        ["target", "updates"],
        "account",
    ),
    (
        "learn_from_edit",
        "对比 AI 初稿与用户修改终稿，提取偏好差异；apply=true 时写入 style_overrides.md（最多保留3组范例）",
        {
            "ai_draft": {"type": "string"},
            "user_final": {"type": "string"},
            "target": {"type": "string", "description": "copy / cover_prompt / title"},
            "apply": {"type": "boolean"},
            "candidate_rules": {"type": "array", "items": {"type": "string"}},
        },
        ["ai_draft", "user_final"],
        "account",
    ),
    ("list_rule_history", "列出指定公众号可回滚的规则历史快照", {}, [], "account"),
    (
        "rollback_rule_update",
        "回滚指定公众号规则至上一版或指定 snapshot_id 快照",
        {"snapshot_id": {"type": "string"}},
        [],
        "account",
    ),
    ("audit_rules", "审计指定公众号 style_overrides.md 是否存在体积膨胀、重复规则或范例超限", {}, [], "account"),
]

MUTATING_CONFIG_TOOLS = {
    "upsert_account_config",
    "apply_rule_update",
    "rollback_rule_update",
    "compile_automation_workflows",
}


class AuthState:
    def __init__(self, paths):
        self.paths = paths
        self.lock = threading.Lock()
        self.fail = {}
        self.codes = {}

    def load_state(self):
        try:
            return json.load(open(self.paths.state_file, encoding="utf-8"))
        except Exception:
            return {"clients": {}, "tokens": {}, "refresh": {}}

    def save_state(self, st):
        os.makedirs(self.paths.state_dir, exist_ok=True)
        tmp = self.paths.state_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.paths.state_file)

    def get_password(self):
        os.makedirs(self.paths.state_dir, exist_ok=True)
        if os.path.isfile(self.paths.password_file):
            return open(self.paths.password_file, encoding="utf-8").read().strip()
        pw = secrets.token_urlsafe(18)
        with open(self.paths.password_file, "w", encoding="utf-8") as f:
            f.write(pw + "\n")
        os.chmod(self.paths.password_file, 0o600)
        return pw


class MCPDispatcher:
    def __init__(self, paths=None, readonly_config=None):
        self.paths = paths or WorkspacePaths()
        self.store = AccountStore(paths=self.paths)
        self.asset_store = AssetStore(self.paths.tmp_assets_dir)
        self.outbox_store = OutboxStore(self.paths.outbox_dir)
        self.image_gen = ImageGenerator(self.paths, asset_store=self.asset_store)
        self.wx_client = WeChatClient(
            paths=self.paths, asset_store=self.asset_store, outbox_store=self.outbox_store
        )
        self.rules = RuleManager(self.store)
        if readonly_config is None:
            self.readonly_config = os.environ.get("MCP_READONLY_CONFIG", "").strip() in ("1", "true", "yes")
        else:
            self.readonly_config = bool(readonly_config)

    def _check_writable(self, tool_name):
        if self.readonly_config:
            raise ValueError(f"当前服务处于只读配置模式（MCP_READONLY_CONFIG=1），已禁用 {tool_name}")

    def _build_tools_schema(self, bound_account=None):
        tools = []
        for name, desc, base_props, base_req, scope in TOOL_SPECS:
            props = dict(base_props)
            req = list(base_req)
            if scope == "account":
                aid_prop = dict(ACCOUNT_ID_PROP)
                if bound_account:
                    aid_prop["description"] = f"当前端点已锁定为 {bound_account}（可省略；传入其他账号将被拒绝）"
                props["account_id"] = aid_prop
                if bound_account is None and "account_id" not in req:
                    req.insert(0, "account_id")
            schema = {"type": "object", "properties": props}
            if req:
                schema["required"] = req
            tools.append({"name": name, "description": desc, "inputSchema": schema})
        return tools

    def _call_tool(self, name, args, bound_account=None, allow_local_files=False):
        args = args if isinstance(args, dict) else {}
        if name in MUTATING_CONFIG_TOOLS:
            self._check_writable(name)

        if name == "list_accounts":
            accounts = self.store.list_accounts()
            for acct in accounts:
                aid = acct.get("account_id")
                acct["credentials_ready"] = self.wx_client.has_credentials(aid) if aid else False
            if bound_account:
                accounts = [a for a in accounts if a.get("account_id") == bound_account]
            if not accounts:
                return json.dumps(
                    {
                        "status": "unconfigured",
                        "accounts": [],
                        "next_step": "尚未配置任何公众号。推荐先运行 `wechat-ops init` 生成脱敏模板 `wechat-ops.yaml` 离线填妥后执行 `wechat-ops apply`；如希望在对话中起草，请先调用 list_domain_presets 再调用 upsert_account_config。",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            return json.dumps(
                {"status": "configured", "accounts": accounts, "bound_account": bound_account or None},
                ensure_ascii=False,
                indent=2,
            )

        if name == "onboarding_status":
            gcfg = self.paths.load_global_config()
            accounts = self.store.list_accounts()
            summary = []
            for a in accounts:
                aid = a["account_id"]
                summary.append(
                    {
                        "account_id": aid,
                        "name": a.get("name", aid),
                        "credentials_ready": self.wx_client.has_credentials(aid),
                        "image_policy": a.get("image_policy", "host_native"),
                        "outbox_pending": len(self.outbox_store.list_jobs(aid, status="pending_ip")),
                    }
                )
            return json.dumps(
                {
                    "status": "unconfigured" if not accounts else "configured",
                    "infra_tier": gcfg.get("infra_tier", "L1_local_direct"),
                    "host_archetypes": gcfg.get("host_archetypes", ["muse"]),
                    "image_gen_enabled": bool((gcfg.get("image_gen") or {}).get("enabled")),
                    "readonly_config": self.readonly_config,
                    "home_dir": self.paths.home_dir,
                    "config_template_path": os.path.join(self.paths.home_dir, "wechat-ops.yaml"),
                    "config_template_exists": os.path.isfile(os.path.join(self.paths.home_dir, "wechat-ops.yaml")),
                    "accounts": summary,
                    "workflows_compiled": os.path.isfile(os.path.join(self.paths.workflows_dir, "SUMMARY.md")),
                },
                ensure_ascii=False,
                indent=2,
            )

        if name == "list_domain_presets":
            presets = [
                {
                    "id": p.get("id"),
                    "name": p.get("name"),
                    "summary": p.get("summary"),
                    "default_content_modes": p.get("default_content_modes"),
                    "default_schedule_mode": p.get("default_schedule_mode"),
                    "supports_focus_regions": bool(p.get("supports_focus_regions")),
                    "source_count": len(p.get("sources") or []),
                }
                for p in list_presets()
            ]
            return json.dumps({"presets": presets}, ensure_ascii=False, indent=2)

        if name == "get_shared_skill":
            return self.store.read_shared_skill(args.get("name", ""))

        if name == "get_deai_skills":
            enabled = None
            req_aid = args.get("account_id") or bound_account
            if req_aid:
                aid = self.store.resolve_account(req_aid, bound_account=bound_account)
                enabled = self.store.get_account_meta(aid).get("deai_skills")
            return self.store.read_deai_skills(enabled_names=enabled)

        if name == "generate_image":
            res = self.image_gen.generate(
                prompt=args.get("prompt", ""),
                size=args.get("size", "1024x1536"),
                provider=args.get("provider"),
            )
            return json.dumps(res, ensure_ascii=False, indent=2)

        if name == "upsert_account_config":
            if bound_account and args.get("account_id") and args.get("account_id") != bound_account:
                raise ValueError(f"跨账号拦截：当前端点已锁定 {bound_account}")
            res = self.store.upsert_account_config(args)
            return json.dumps(
                {
                    "account_id": res["account_id"],
                    "action": res["action"],
                    "path": res["path"],
                    "note": "档案已保存并校验通过。凭证 AppSecret 切勿发在对话中，请运行 `wechat-ops set-secret --account "
                    f"{res['account_id']}` 或使用带口令的 `/setup/secrets` 录入。",
                },
                ensure_ascii=False,
                indent=2,
            )

        if name == "compile_automation_workflows":
            res = compile_workflows(
                self.store,
                self.paths,
                base_url=args.get("base_url"),
                archetypes=args.get("archetypes"),
            )
            return json.dumps(res, ensure_ascii=False, indent=2)

        if name == "list_outbox":
            aid_filter = args.get("account_id") or bound_account
            jobs = self.outbox_store.list_jobs(account_id=aid_filter, status=args.get("status"))
            return json.dumps({"jobs": jobs}, ensure_ascii=False, indent=2)

        spec_names = {t[0] for t in TOOL_SPECS}
        if name not in spec_names:
            raise ValueError(f"未知工具 {name}")

        aid = self.store.resolve_account(args.get("account_id"), bound_account=bound_account)

        if name == "get_account_profile":
            _, _, raw = self.store.get_account_profile(aid)
            return raw
        if name == "get_effective_rules":
            return self.store.get_effective_rules(aid, skill_name=args.get("skill"))
        if name == "get_operations_manual":
            return self.store.read_account_file(aid, "manual.md")
        if name == "get_tietu_skill":
            return self.store.get_effective_rules(aid, skill_name="tietu_base")
        if name == "get_source_rules":
            return self.store.read_account_file(aid, "sources.md")
        if name == "get_daily_log":
            return self.store.read_account_file(aid, os.path.join("logs", "daily_log.md"))
        if name == "get_analysis_log":
            return self.store.read_account_file(aid, os.path.join("logs", "analysis_log.md"))
        if name == "get_topic_pool":
            return self.store.read_account_file(aid, os.path.join("logs", "topic_pool.md"))
        if name == "get_pending":
            return self.store.read_account_file(aid, os.path.join("logs", "pending.md"))
        if name == "append_daily_log":
            return self.store.append_account_log(aid, "daily_log.md", args.get("text", ""))
        if name == "append_analysis_log":
            return self.store.append_account_log(aid, "analysis_log.md", args.get("text", ""))
        if name == "append_topic_pool":
            return self.store.append_account_log(aid, "topic_pool.md", args.get("text", ""))
        if name == "append_pending":
            return self.store.append_account_log(aid, "pending.md", args.get("text", ""))
        if name == "get_run_instructions":
            return self.store.build_run_instructions(aid, args.get("shift"), args.get("host_archetype"))
        if name == "get_status":
            meta = self.store.get_account_meta(aid)
            cred_ok = self.wx_client.has_credentials(aid)
            log = self.store.read_account_file(aid, os.path.join("logs", "daily_log.md"))
            tail = "\n".join(log.strip().splitlines()[-15:])
            pending_ip = len(self.outbox_store.list_jobs(aid, status="pending_ip"))
            return (
                f"当前时间（北京时间）：{now_str()}\n"
                f"账号：{meta.get('name', aid)}（{aid}）\n"
                f"允许形态：{', '.join(meta.get('content_modes', []))}\n"
                f"部署档位：{self.paths.load_global_config().get('infra_tier', 'L1_local_direct')}\n"
                f"生图策略：{meta.get('image_policy', 'host_native')}\n"
                f"凭证就绪：{'是' if cred_ok else '否'}\n"
                f"待补推 Outbox (pending_ip)：{pending_ip} 篇\n"
                f"防重复日志末尾15行：\n{tail}"
            )
        if name == "check_wechat":
            meta = self.store.get_account_meta(aid)
            return self.wx_client.check_account(aid, meta.get("name", aid))
        if name == "list_wechat_drafts":
            meta = self.store.get_account_meta(aid)
            return self.wx_client.list_drafts(aid, meta.get("name", aid), args.get("offset", 0), args.get("count", 20))
        if name == "push_wechat_tietu":
            meta = self.store.get_account_meta(aid)
            return self.wx_client.push_tietu(
                aid,
                meta,
                args,
                allow_local_files=allow_local_files,
                export_only=bool(args.get("export_only", False)),
            )
        if name == "push_wechat_article":
            meta = self.store.get_account_meta(aid)
            return self.wx_client.push_article(
                aid,
                meta,
                args,
                allow_local_files=allow_local_files,
                export_only=bool(args.get("export_only", False)),
            )
        if name == "retry_outbox":
            results = self.wx_client.flush_outbox(aid, self.store, job_id=args.get("job_id"))
            return json.dumps({"account_id": aid, "results": results}, ensure_ascii=False, indent=2)
        if name == "apply_rule_update":
            res = self.rules.apply_rule_update(
                aid,
                target=args.get("target", ""),
                updates=args.get("updates"),
                reason=args.get("reason", ""),
                verify_metric=args.get("verify_metric", ""),
            )
            return json.dumps(res, ensure_ascii=False, indent=2)
        if name == "learn_from_edit":
            apply_flag = bool(args.get("apply", False))
            if apply_flag:
                self._check_writable("learn_from_edit(apply=True)")
            res = self.rules.learn_from_edit(
                aid,
                ai_draft=args.get("ai_draft", ""),
                user_final=args.get("user_final", ""),
                target=args.get("target", "copy"),
                apply=apply_flag,
                candidate_rules=args.get("candidate_rules"),
            )
            return json.dumps(res, ensure_ascii=False, indent=2)
        if name == "list_rule_history":
            return json.dumps({"history": self.rules.list_history(aid)}, ensure_ascii=False, indent=2)
        if name == "rollback_rule_update":
            res = self.rules.rollback(aid, snapshot_id=args.get("snapshot_id"))
            return json.dumps(res, ensure_ascii=False, indent=2)
        if name == "audit_rules":
            return json.dumps(self.rules.audit_rules(aid), ensure_ascii=False, indent=2)
        raise ValueError(f"未实现的工具 {name}")

    def _list_resources(self, bound_account=None):
        resources = [
            {"uri": "ops://shared/skills/tietu_base", "name": "通用贴图规范", "mimeType": "text/markdown"},
            {"uri": "ops://shared/skills/article_base", "name": "通用长图文规范", "mimeType": "text/markdown"},
            {"uri": "ops://shared/skills/ops_methodology", "name": "通用运营方法论", "mimeType": "text/markdown"},
        ]
        accounts = self.store.list_accounts()
        if bound_account:
            accounts = [a for a in accounts if a.get("account_id") == bound_account]
        for acct in accounts:
            aid = acct["account_id"]
            label = acct.get("name", aid)
            for key, title in [
                ("profile.md", "清单"),
                ("style_overrides.md", "风格覆写"),
                ("manual.md", "运营手册"),
                ("sources.md", "信源规则"),
                ("logs/daily_log.md", "防重复日志"),
                ("logs/analysis_log.md", "分析日志"),
                ("logs/topic_pool.md", "选题池"),
                ("logs/pending.md", "待确认清单"),
            ]:
                resources.append({"uri": f"ops://accounts/{aid}/{key}", "name": f"{label} - {title}", "mimeType": "text/markdown"})
        return resources

    def _read_resource(self, uri, bound_account=None):
        for sname in ("tietu_base", "article_base", "ops_methodology"):
            if uri == f"ops://shared/skills/{sname}":
                return self.store.read_shared_skill(sname)
        prefix = "ops://accounts/"
        if uri.startswith(prefix):
            rest = uri[len(prefix) :]
            if "/" not in rest:
                raise ValueError("resource not found")
            aid_raw, rel = rest.split("/", 1)
            aid = self.store.resolve_account(aid_raw, bound_account=bound_account)
            allowed = {
                "profile.md",
                "style_overrides.md",
                "manual.md",
                "sources.md",
                "logs/daily_log.md",
                "logs/analysis_log.md",
                "logs/topic_pool.md",
                "logs/pending.md",
            }
            if rel not in allowed:
                raise ValueError("resource not found")
            return self.store.read_account_file(aid, rel)
        raise ValueError("resource not found")

    def _list_prompts(self, bound_account=None):
        prompts = []
        accounts = self.store.list_accounts()
        if bound_account:
            accounts = [a for a in accounts if a.get("account_id") == bound_account]
        if not accounts:
            return [{"name": "onboard:start", "description": "交互式建档引导（逐题配置新公众号）"}]
        for acct in accounts:
            aid = acct["account_id"]
            label = acct.get("name", aid)
            shifts = acct.get("shifts") if isinstance(acct.get("shifts"), dict) else {}
            if acct.get("schedule_mode") == "shifts" and shifts:
                for shift_key, shift_cfg in shifts.items():
                    s_label = shift_cfg.get("label", shift_key) if isinstance(shift_cfg, dict) else shift_key
                    prompts.append({"name": f"run:{aid}:{shift_key}", "description": f"{label} - {s_label}"})
            else:
                prompts.append({"name": f"run:{aid}", "description": f"{label} - 执行运营班次"})
        return prompts

    def handle_rpc(self, req, bound_account=None, allow_local_files=False):
        if not isinstance(req, dict):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
        method = req.get("method", "")
        rid = req.get("id")
        params = req.get("params") or {}
        if rid is None:
            return None

        def result(obj):
            return {"jsonrpc": "2.0", "id": rid, "result": obj}

        def error(code, msg):
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}}

        if method == "initialize":
            pv = params.get("protocolVersion") or "2025-03-26"
            if not self.store.list_accounts():
                scope_tip = (
                    "当前为 0 账号冷启动状态：推荐先引导用户运行 `wechat-ops init` 编辑 `wechat-ops.yaml` 后执行 `wechat-ops apply`；"
                    "若用户希望在对话中起草，可先调用 list_domain_presets 再调用 upsert_account_config 与 compile_automation_workflows。"
                )
            elif bound_account:
                scope_tip = f"当前端点已锁定公众号 {bound_account}。"
            else:
                scope_tip = "先调用 list_accounts 确认目标公众号 account_id。"
            return result(
                {
                    "protocolVersion": pv,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": "wechat-auto-ops", "version": __version__},
                    "instructions": (
                        f"多公众号通用运营 MCP 服务。{scope_tip}"
                        "先读生效规则与运营手册，只建草稿绝不发表或删除；绝不在对话中索取 AppSecret 或 API Key。"
                    ),
                }
            )
        if method == "ping":
            return result({})
        if method == "tools/list":
            return result({"tools": self._build_tools_schema(bound_account=bound_account)})
        if method == "tools/call":
            try:
                text = self._call_tool(
                    params.get("name", ""),
                    params.get("arguments"),
                    bound_account=bound_account,
                    allow_local_files=allow_local_files,
                )
                return result({"content": [{"type": "text", "text": text}], "isError": False})
            except Exception as exc:
                return result({"content": [{"type": "text", "text": f"错误：{exc}"}], "isError": True})
        if method == "resources/list":
            return result({"resources": self._list_resources(bound_account=bound_account)})
        if method == "resources/read":
            uri = params.get("uri", "")
            try:
                text = self._read_resource(uri, bound_account=bound_account)
                return result({"contents": [{"uri": uri, "mimeType": "text/markdown", "text": text}]})
            except ValueError as exc:
                return error(-32602, str(exc))
        if method == "prompts/list":
            return result({"prompts": self._list_prompts(bound_account=bound_account)})
        if method == "prompts/get":
            pname = params.get("name", "")
            if pname == "onboard:start":
                return result(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": {
                                    "type": "text",
                                    "text": "请先调用 onboarding_status 和 list_domain_presets，然后优先引导我使用 `wechat-ops init` 填写 `wechat-ops.yaml` 模板（或在对话里帮我起草配置并调用 upsert_account_config）。不要向我索取 AppSecret 或 API Key。",
                                },
                            }
                        ]
                    }
                )
            if not pname.startswith("run:"):
                return error(-32602, "prompt not found")
            parts = pname.split(":", 2)
            req_aid = parts[1] if len(parts) > 1 else ""
            shift = parts[2] if len(parts) > 2 else None
            try:
                aid = self.store.resolve_account(req_aid, bound_account=bound_account)
                text = self.store.build_run_instructions(aid, shift)
            except Exception as exc:
                return error(-32602, str(exc))
            return result({"messages": [{"role": "user", "content": {"type": "text", "text": text}}]})
        return error(-32601, f"method not found: {method}")


def _extract_mcp_bound(path):
    if path == "/mcp":
        return True, None
    if path.startswith("/mcp/"):
        raw_id = path[len("/mcp/") :]
        if "/" in raw_id or not raw_id:
            return False, None
        return True, raw_id
    return False, None


def create_http_server(host="127.0.0.1", port=18787, base_url=None, paths=None, dispatcher=None, auth=None):
    ws = paths or WorkspacePaths()
    disp = dispatcher or MCPDispatcher(paths=ws)
    auth_state = auth or AuthState(ws)
    auth_state.get_password()
    base = (base_url or os.environ.get("MCP_BASE_URL") or f"http://{host}:{port}").rstrip("/")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *a):
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % a))

        def send_rpc(self, obj, extra=None):
            accept = self.headers.get("Accept") or ""
            payload = json.dumps(obj, ensure_ascii=False)
            if "text/event-stream" in accept:
                body = f"event: message\ndata: {payload}\n\n".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
            else:
                body = payload.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()

        def send_json(self, code, obj, extra=None):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def send_html(self, code, content):
            body = content.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def body(self):
            max_bytes = 60 * 1024 * 1024
            te = (self.headers.get("Transfer-Encoding") or "").lower()
            if "chunked" in te:
                chunks = []
                total = 0
                while True:
                    size_line = self.rfile.readline(65536)
                    if not size_line:
                        raise ValueError("truncated chunked body")
                    size_str = size_line.split(b";", 1)[0].strip()
                    if not size_str:
                        raise ValueError("empty chunk size")
                    try:
                        chunk_len = int(size_str, 16)
                    except ValueError:
                        raise ValueError("invalid chunk size")
                    if chunk_len < 0:
                        raise ValueError("negative chunk size")
                    if chunk_len == 0:
                        while True:
                            trailer = self.rfile.readline(65536)
                            if trailer in (b"", b"\r\n", b"\n"):
                                break
                        break
                    total += chunk_len
                    if total > max_bytes:
                        raise ValueError("request body too large")
                    data = self.rfile.read(chunk_len)
                    if len(data) != chunk_len:
                        raise ValueError("truncated chunk data")
                    chunks.append(data)
                    crlf = self.rfile.readline(4)
                    if crlf not in (b"\r\n", b"\n"):
                        raise ValueError("missing chunk terminator")
                return b"".join(chunks)

            raw_len = self.headers.get("Content-Length")
            if not raw_len:
                return b""
            try:
                n = int(raw_len)
            except ValueError:
                raise ValueError("invalid Content-Length")
            if n < 0 or n > max_bytes:
                raise ValueError("invalid Content-Length")
            return self.rfile.read(n) if n else b""

        def authed(self):
            h = self.headers.get("Authorization") or ""
            if not h.startswith("Bearer "):
                return False
            th = hashlib.sha256(h[7:].strip().encode()).hexdigest()
            with auth_state.lock:
                st = auth_state.load_state()
                exp = st["tokens"].get(th)
            return bool(exp and exp > time.time())

        def unauthorized(self, resource_path="/.well-known/oauth-protected-resource"):
            self.send_json(
                401,
                {"error": "unauthorized"},
                {"WWW-Authenticate": f'Bearer resource_metadata="{base}{resource_path}"'},
            )

        def authorize_page(self, q, err):
            fields = "".join(
                f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">'
                for k, v in q.items()
            )
            page = f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>WeChat Ops MCP 授权</title></head>
<body style="font-family:sans-serif;max-width:420px;margin:60px auto;padding:0 16px">
<h2>WeChat Ops MCP</h2>
<p>有应用请求连接你的多公众号运营服务。输入授权口令确认。</p>
{f'<p style="color:red">{html.escape(err)}</p>' if err else ''}
<form method="post" action="/authorize">{fields}
<input type="password" name="password" placeholder="授权口令" autofocus style="width:100%;padding:10px;font-size:16px;box-sizing:border-box">
<button style="width:100%;padding:12px;margin-top:12px;font-size:16px">授权连接</button>
</form></body></html>"""
            self.send_html(200, page)

        def secrets_page(self, msg="", err=""):
            accounts = disp.store.list_accounts()
            options = "".join(
                f'<option value="{html.escape(a["account_id"])}">{html.escape(a.get("name", a["account_id"]))} ({html.escape(a["account_id"])})</option>'
                for a in accounts
            )
            page = f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>安全凭证录入</title></head>
<body style="font-family:sans-serif;max-width:480px;margin:48px auto;padding:0 16px">
<h2>安全凭证录入（0600 本地存储）</h2>
<p>密钥直接写入本地/服务器 0600 权限文件，绝不经过大模型上下文。</p>
{f'<p style="color:green">{html.escape(msg)}</p>' if msg else ''}
{f'<p style="color:red">{html.escape(err)}</p>' if err else ''}
<form method="post" action="/setup/secrets">
<label>授权口令（必填）</label><br>
<input type="password" name="password" required style="width:100%;padding:8px;margin:6px 0 12px;box-sizing:border-box">
<label>公众号 account_id</label><br>
{f'<select name="account_id" style="width:100%;padding:8px;margin:6px 0 12px">{options}</select>' if options else '<input name="account_id" placeholder="demo-account" style="width:100%;padding:8px;margin:6px 0 12px;box-sizing:border-box">'}
<label>WeChat AppID</label><br>
<input name="appid" placeholder="wx..." style="width:100%;padding:8px;margin:6px 0 12px;box-sizing:border-box">
<label>WeChat AppSecret（留空则不更新）</label><br>
<input type="password" name="secret" style="width:100%;padding:8px;margin:6px 0 12px;box-sizing:border-box">
<hr>
<label>可选：生图 Provider 名称（需与 config.json 一致）</label><br>
<input name="image_provider" placeholder="例如 openai 或 gemini" style="width:100%;padding:8px;margin:6px 0 12px;box-sizing:border-box">
<label>可选：生图 API Key</label><br>
<input type="password" name="image_api_key" style="width:100%;padding:8px;margin:6px 0 12px;box-sizing:border-box">
<button style="width:100%;padding:12px;font-size:16px">安全保存凭证</button>
</form></body></html>"""
            self.send_html(200, page)

        def do_GET(self):
            u = urlparse(self.path)
            p = u.path.rstrip("/") or "/"
            if p == "/.well-known/oauth-authorization-server":
                return self.send_json(
                    200,
                    {
                        "issuer": base,
                        "authorization_endpoint": base + "/authorize",
                        "token_endpoint": base + "/token",
                        "registration_endpoint": base + "/register",
                        "response_types_supported": ["code"],
                        "grant_types_supported": ["authorization_code", "refresh_token"],
                        "code_challenge_methods_supported": ["S256", "plain"],
                        "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
                        "scopes_supported": ["ops"],
                    },
                )
            if p in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
                return self.send_json(
                    200,
                    {
                        "resource": base + "/mcp",
                        "authorization_servers": [base],
                        "scopes_supported": ["ops"],
                        "bearer_methods_supported": ["header"],
                    },
                )
            prm_prefix = "/.well-known/oauth-protected-resource/mcp/"
            if p.startswith(prm_prefix):
                aid_raw = p[len(prm_prefix) :]
                if not disp.store.account_exists(aid_raw):
                    return self.send_json(404, {"error": "account_not_found"})
                return self.send_json(
                    200,
                    {
                        "resource": f"{base}/mcp/{aid_raw}",
                        "authorization_servers": [base],
                        "scopes_supported": ["ops"],
                        "bearer_methods_supported": ["header"],
                    },
                )
            if p == "/authorize":
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                return self.authorize_page(q, "")
            if p == "/setup/secrets":
                return self.secrets_page()
            if p == "/health":
                accts = disp.store.list_accounts()
                return self.send_json(
                    200,
                    {
                        "ok": True,
                        "version": __version__,
                        "status": "unconfigured" if not accts else "configured",
                        "time": now_str(),
                        "accounts": [a["account_id"] for a in accts],
                    },
                )
            is_mcp, bound = _extract_mcp_bound(p)
            if is_mcp:
                if not self.authed():
                    meta_path = f"/.well-known/oauth-protected-resource/mcp/{bound}" if bound else "/.well-known/oauth-protected-resource"
                    return self.unauthorized(meta_path)
                return self.send_json(405, {"error": "method_not_allowed", "detail": "use POST JSON-RPC"}, {"Allow": "POST"})
            return self.send_json(404, {"error": "not_found"})

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_DELETE(self):
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            u = urlparse(self.path)
            p = u.path.rstrip("/") or "/"
            try:
                raw = self.body()
            except ValueError as exc:
                return self.send_json(400, {"error": "bad_request", "detail": str(exc)})

            if p == "/setup/secrets":
                q = {k: v[0] for k, v in parse_qs(raw.decode(errors="replace")).items()}
                if not hmac.compare_digest(q.get("password", ""), auth_state.get_password()):
                    return self.secrets_page(err="授权口令不正确")
                sec_data = ws.load_secrets()
                saved = []
                aid = (q.get("account_id") or "").strip()
                appid = (q.get("appid") or "").strip()
                secret = (q.get("secret") or "").strip()
                if aid and appid and secret:
                    validate_account_id(aid)
                    sec_data["accounts"][aid] = {"appid": appid, "secret": secret}
                    saved.append(f"公众号凭证({aid})")
                iprov = (q.get("image_provider") or "").strip()
                ikey = (q.get("image_api_key") or "").strip()
                if iprov and ikey:
                    sec_data["image_providers"][iprov] = {"api_key": ikey}
                    saved.append(f"生图Key({iprov})")
                if not saved:
                    return self.secrets_page(err="请至少完整填写公众号凭证（account_id/appid/secret）或生图 Key")
                ws.save_secrets(sec_data)
                return self.secrets_page(msg=f"已安全写入 0600 凭证文件：{', '.join(saved)}")

            if p == "/register":
                try:
                    req = json.loads(raw or b"{}")
                except Exception:
                    req = {}
                cid = "client-" + secrets.token_urlsafe(12)
                with auth_state.lock:
                    st = auth_state.load_state()
                    st["clients"][cid] = {
                        "redirect_uris": req.get("redirect_uris", []),
                        "client_name": req.get("client_name", ""),
                        "created": time.time(),
                    }
                    auth_state.save_state(st)
                return self.send_json(
                    201,
                    {
                        "client_id": cid,
                        "redirect_uris": req.get("redirect_uris", []),
                        "grant_types": ["authorization_code", "refresh_token"],
                        "response_types": ["code"],
                        "token_endpoint_auth_method": "none",
                    },
                )

            if p == "/authorize":
                q = {k: v[0] for k, v in parse_qs(raw.decode(errors="replace")).items()}
                ip = self.client_address[0]
                cnt, until = auth_state.fail.get(ip, [0, 0])
                if until > time.time():
                    return self.authorize_page(q, "尝试次数过多，请稍后再试")
                if not hmac.compare_digest(q.get("password", ""), auth_state.get_password()):
                    cnt += 1
                    auth_state.fail[ip] = [cnt, time.time() + 600 if cnt >= 5 else 0]
                    return self.authorize_page(q, "口令不正确")
                auth_state.fail.pop(ip, None)
                redirect = q.get("redirect_uri", "")
                with auth_state.lock:
                    st = auth_state.load_state()
                    client = st["clients"].get(q.get("client_id", ""))
                if client and client.get("redirect_uris") and redirect not in client["redirect_uris"]:
                    return self.send_json(400, {"error": "redirect_uri_mismatch"})
                if not redirect.startswith(("https://", "http://127.0.0.1", "http://localhost")):
                    return self.send_json(400, {"error": "bad_redirect_uri"})
                code = secrets.token_urlsafe(32)
                auth_state.codes[code] = {
                    "client_id": q.get("client_id", ""),
                    "redirect_uri": redirect,
                    "challenge": q.get("code_challenge", ""),
                    "method": q.get("code_challenge_method", "plain"),
                    "exp": time.time() + 600,
                }
                sep = "&" if "?" in redirect else "?"
                loc = f"{redirect}{sep}code={quote(code)}"
                if q.get("state"):
                    loc += f"&state={quote(q['state'])}"
                self.send_response(302)
                self.send_header("Location", loc)
                self.end_headers()
                return

            if p == "/token":
                q = {k: v[0] for k, v in parse_qs(raw.decode(errors="replace")).items()}
                grant = q.get("grant_type")
                with auth_state.lock:
                    st = auth_state.load_state()
                    ok = False
                    if grant == "authorization_code":
                        c = auth_state.codes.pop(q.get("code", ""), None)
                        if c and c["exp"] > time.time():
                            verifier = q.get("code_verifier", "")
                            if c["challenge"]:
                                if c["method"] == "S256":
                                    digest = (
                                        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                                        .rstrip(b"=")
                                        .decode()
                                    )
                                    ok = hmac.compare_digest(digest, c["challenge"])
                                else:
                                    ok = hmac.compare_digest(verifier, c["challenge"])
                            else:
                                ok = True
                    elif grant == "refresh_token":
                        rh = hashlib.sha256(q.get("refresh_token", "").encode()).hexdigest()
                        if st["refresh"].get(rh, 0) > time.time():
                            del st["refresh"][rh]
                            ok = True
                    if not ok:
                        return self.send_json(400, {"error": "invalid_grant"})
                    access = secrets.token_urlsafe(32)
                    refresh = secrets.token_urlsafe(32)
                    st["tokens"][hashlib.sha256(access.encode()).hexdigest()] = time.time() + 30 * 86400
                    st["refresh"][hashlib.sha256(refresh.encode()).hexdigest()] = time.time() + 180 * 86400
                    st["tokens"] = {k: v for k, v in st["tokens"].items() if v > time.time()}
                    st["refresh"] = {k: v for k, v in st["refresh"].items() if v > time.time()}
                    auth_state.save_state(st)
                return self.send_json(
                    200,
                    {
                        "access_token": access,
                        "token_type": "Bearer",
                        "expires_in": 30 * 86400,
                        "refresh_token": refresh,
                        "scope": "ops",
                    },
                )

            is_mcp, bound = _extract_mcp_bound(p)
            if is_mcp:
                if bound is not None:
                    try:
                        validate_account_id(bound)
                    except ValueError as exc:
                        return self.send_json(404, {"error": "account_not_found", "detail": str(exc)})
                    if not disp.store.account_exists(bound):
                        return self.send_json(404, {"error": "account_not_found", "detail": f"账号不存在: {bound}"})
                if not self.authed():
                    meta_path = f"/.well-known/oauth-protected-resource/mcp/{bound}" if bound else "/.well-known/oauth-protected-resource"
                    return self.unauthorized(meta_path)
                try:
                    req = json.loads(raw or b"{}")
                except Exception:
                    return self.send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
                if isinstance(req, list):
                    outs = [disp.handle_rpc(r, bound_account=bound, allow_local_files=False) for r in req]
                    outs = [o for o in outs if o is not None]
                    if not outs:
                        self.send_response(202)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    return self.send_rpc(outs[0] if len(outs) == 1 else outs)
                out = disp.handle_rpc(req, bound_account=bound, allow_local_files=False)
                if out is None:
                    self.send_response(202)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                extra = {}
                if req.get("method") == "initialize":
                    extra["Mcp-Session-Id"] = secrets.token_urlsafe(24)
                return self.send_rpc(out, extra)

            return self.send_json(404, {"error": "not_found"})

    return ThreadingHTTPServer((host, port), Handler)


def run_stdio(bound_account=None, paths=None):
    ws = paths or WorkspacePaths()
    disp = MCPDispatcher(paths=ws)
    if bound_account:
        bound_account = validate_account_id(bound_account)
        if not disp.store.account_exists(bound_account):
            sys.stderr.write(f"错误：绑定账号不存在: {bound_account}\n")
            sys.exit(2)
    sys.stderr.write(f"wechat-auto-ops MCP stdio ready (version={__version__}, account={bound_account or '*'})\n")
    sys.stderr.flush()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except Exception:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        if isinstance(req, list):
            outs = [disp.handle_rpc(r, bound_account=bound_account, allow_local_files=True) for r in req]
            outs = [o for o in outs if o is not None]
            if outs:
                sys.stdout.write(json.dumps(outs[0] if len(outs) == 1 else outs, ensure_ascii=False) + "\n")
                sys.stdout.flush()
            continue
        out = disp.handle_rpc(req, bound_account=bound_account, allow_local_files=True)
        if out is not None:
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(description="Open-source Multi-Account WeChat Ops MCP Server")
    parser.add_argument("--stdio", action="store_true", help="Run over stdin/stdout JSON-RPC (enables local file ImageRef)")
    parser.add_argument("--account", default=None, help="Lock session to a single account_id")
    parser.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "18787")))
    parser.add_argument("--base-url", default=os.environ.get("MCP_BASE_URL", ""))
    args = parser.parse_args()

    if args.stdio:
        run_stdio(bound_account=args.account)
        return
    srv = create_http_server(host=args.host, port=args.port, base_url=args.base_url or None)
    print(f"wechat-auto-ops MCP v{__version__} listening {args.host}:{args.port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
