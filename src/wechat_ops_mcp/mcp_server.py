"""Multi-account WeChat Ops Core MCP Server (stdio JSON-RPC).

Features:
- 0-account cold start with dynamic onboarding instructions
- Optional single-account session lock (--account <account_id>)
- Unified ImageRef (file:// / local path, asset://, https://, base64)
- Server-side generate_image returning short asset:// handles
- MCP_READONLY_CONFIG=1 switch to lock config/rule mutation tools
"""
import argparse
import json
import os
import sys

from . import __version__
from .account_store import AccountStore, validate_account_id
from .image_gen import AssetStore, ImageGenerator
from .outbox import OutboxStore
from .paths import WorkspacePaths, now_str
from .presets import list_presets
from .rule_manager import RuleManager
from .wechat_client import WeChatClient

ACCOUNT_ID_PROP = {
    "type": "string",
    "description": "公众号 account_id（可通过 list_accounts 查看；若通过 --account 锁定会话则可省略，传入其他账号会被硬拦截）",
}

# (name, description, properties, required_fields, scope)
TOOL_SPECS = [
    ("list_accounts", "列出所有已配置公众号（0 账号冷启动时返回 unconfigured 引导信息）", {}, [], "global"),
    ("onboarding_status", "查看全局初始化状态：已配账号、凭证就绪情况、出口模式与下一步引导", {}, [], "global"),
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
        "服务端生成图片并返回短句柄 asset://<id>（像素 0 字节经过大模型上下文）",
        {
            "prompt": {"type": "string", "description": "完整生图提示词"},
            "size": {"type": "string", "description": "尺寸，如 1024x1536（3:4 竖版）或 1024x1024"},
            "provider": {"type": "string", "description": "可选：指定 config.json 中配置的 provider 名称"},
        },
        ["prompt"],
        "global",
    ),
    (
        "list_outbox",
        "查看本地 Outbox 暂存/导出任务列表（local_export 或 direct 40164 pending_ip）",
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
        "推送贴图（newspic）到指定公众号草稿箱（只建草稿绝不发表；local_export 自动导出成品包，direct 遇 40164 自动暂存 Outbox）。图片支持本地路径/file://、asset://、https:// 与 base64。",
        {
            "title": {"type": "string"},
            "content": {"type": "string"},
            "author": {"type": "string"},
            "image_base64": {"type": "string", "description": "单图引用（file:// / asset:// / https:// / base64）"},
            "images": {"type": "array", "items": {"type": "string"}, "description": "多图引用数组"},
            "export_only": {"type": "boolean", "description": "可选：强制仅导出本地成品包"},
        },
        ["title", "content"],
        "account",
    ),
    (
        "push_wechat_article",
        "推送长图文（news）到指定公众号草稿箱（只建草稿绝不发表；local_export 自动导出成品包，direct 遇 40164 自动暂存 Outbox）。",
        {
            "title": {"type": "string"},
            "author": {"type": "string"},
            "digest": {"type": "string"},
            "content_html": {"type": "string"},
            "images": {"type": "array", "items": {"type": "string"}},
            "cover_base64": {"type": "string", "description": "封面图引用（file:// / asset:// / https:// / base64）"},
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
}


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
                    aid_prop["description"] = f"当前会话已锁定为 {bound_account}（可省略；传入其他账号将被拒绝）"
                props["account_id"] = aid_prop
                if bound_account is None and "account_id" not in req:
                    req.insert(0, "account_id")
            schema = {"type": "object", "properties": props}
            if req:
                schema["required"] = req
            tools.append({"name": name, "description": desc, "inputSchema": schema})
        return tools

    def _call_tool(self, name, args, bound_account=None, allow_local_files=True):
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
                    "delivery_mode": gcfg.get("delivery_mode", "local_export"),
                    "image_gen_enabled": bool((gcfg.get("image_gen") or {}).get("enabled")),
                    "readonly_config": self.readonly_config,
                    "home_dir": self.paths.home_dir,
                    "config_template_path": os.path.join(self.paths.home_dir, "wechat-ops.yaml"),
                    "config_template_exists": os.path.isfile(os.path.join(self.paths.home_dir, "wechat-ops.yaml")),
                    "accounts": summary,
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
                raise ValueError(f"跨账号拦截：当前会话已锁定 {bound_account}")
            res = self.store.upsert_account_config(args)
            return json.dumps(
                {
                    "account_id": res["account_id"],
                    "action": res["action"],
                    "path": res["path"],
                    "note": "档案已保存并校验通过。凭证 AppSecret 切勿发在对话中，请运行 `wechat-ops set-secret --account "
                    f"{res['account_id']}` 安全录入至 0600 本地文件。",
                },
                ensure_ascii=False,
                indent=2,
            )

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
            return self.store.build_run_instructions(aid, args.get("shift"))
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
                f"出口模式：{self.paths.load_global_config().get('delivery_mode', 'local_export')}\n"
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

    def handle_rpc(self, req, bound_account=None, allow_local_files=True):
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
                    "若用户希望在对话中起草，可先调用 list_domain_presets 再调用 upsert_account_config。"
                )
            elif bound_account:
                scope_tip = f"当前会话已锁定公众号 {bound_account}。"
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
                        f"多公众号通用运营核心 MCP 服务。{scope_tip}"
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
    parser = argparse.ArgumentParser(description="Core stdio Multi-Account WeChat Ops MCP Server")
    parser.add_argument("--stdio", action="store_true", help="Compatibility flag (stdio is the default and only transport)")
    parser.add_argument("--account", default=None, help="Lock session to a single account_id")
    parser.add_argument("--home", default=None, help="Override WECHAT_OPS_HOME directory")
    args = parser.parse_args()
    ws = WorkspacePaths(home_dir=args.home)
    run_stdio(bound_account=args.account, paths=ws)


if __name__ == "__main__":
    main()
