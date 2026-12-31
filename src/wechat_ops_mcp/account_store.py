"""Multi-account store with 0-account cold start, 3-layer rule inheritance, and safe logging."""
import os
import re

from .frontmatter import dump_frontmatter, format_scalar, parse_frontmatter
from .paths import (
    BUILTIN_SHARED_DIR,
    VALID_IMAGE_POLICIES,
    WorkspacePaths,
    now_str,
    today_str,
)
from .presets import get_preset, render_noise_filters, render_sources_table

ACCOUNT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

VALID_MODES = {"tietu", "article"}
VALID_SCHEDULES = {"shifts", "weekly", "adhoc"}

ALLOWED_LOGS = {
    "daily_log.md",
    "analysis_log.md",
    "topic_pool.md",
    "pending.md",
    "rule_changelog.tsv",
}

SHARED_SKILLS = {
    "tietu_base": os.path.join("skills", "tietu_base.md"),
    "article_base": os.path.join("skills", "article_base.md"),
    "ops_methodology": os.path.join("skills", "ops_methodology.md"),
}

ALL_DEAI_FILES = [
    "humanizer-zh.md",
    "shuorenhua.md",
    "de-ai-writing.md",
    "humanizer-chinese.md",
]

REQUIRED_ACCOUNT_FILES = [
    "profile.md",
    "manual.md",
    "sources.md",
    os.path.join("logs", "daily_log.md"),
    os.path.join("logs", "analysis_log.md"),
    os.path.join("logs", "topic_pool.md"),
    os.path.join("logs", "pending.md"),
]

MAX_APPEND_CHARS = 20000


def validate_account_id(account_id):
    if not isinstance(account_id, str):
        raise ValueError("account_id 必须是字符串")
    aid = account_id.strip()
    if not aid:
        raise ValueError("account_id 不能为空")
    if not ACCOUNT_ID_RE.match(aid):
        raise ValueError(
            f"非法 account_id: {aid!r}（仅允许小写字母、数字、连字符 -、下划线 _，且以字母或数字开头，长度 1-64）"
        )
    return aid


def _check_positive_int(value, field_name, errors, max_cap=None):
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        errors.append(f"{field_name} 必须是正整数，当前值: {value!r}")
        return
    if max_cap is not None and value > max_cap:
        errors.append(f"{field_name} ({value}) 超过微信接口上限 {max_cap}")


def validate_account_dir(account_dir, account_id):
    errors = []
    if not ACCOUNT_ID_RE.match(account_id):
        errors.append(f"非法目录名/account_id: {account_id!r}（仅允许小写字母、数字、-、_）")

    for rel in REQUIRED_ACCOUNT_FILES:
        if not os.path.isfile(os.path.join(account_dir, rel)):
            errors.append(f"缺少必要文件: {rel}")

    profile_path = os.path.join(account_dir, "profile.md")
    meta = {}
    if os.path.isfile(profile_path):
        raw = open(profile_path, encoding="utf-8", errors="replace").read()
        try:
            meta, _ = parse_frontmatter(raw)
        except Exception as exc:
            errors.append(f"profile.md frontmatter 解析失败: {exc}")
            return meta, errors

        if not meta:
            errors.append("profile.md 缺少 YAML frontmatter")
            return meta, errors

        declared_id = meta.get("account_id")
        if declared_id != account_id:
            errors.append(f"profile.md account_id ({declared_id!r}) 与目录名 ({account_id!r}) 不一致")

        name = str(meta.get("name") or "").strip()
        if not name:
            errors.append("profile.md 缺少非空字段 name")

        modes = meta.get("content_modes")
        if not isinstance(modes, list) or not modes:
            errors.append("content_modes 必须是非空数组，例如 [tietu] 或 [tietu, article]")
        else:
            invalid_modes = [m for m in modes if m not in VALID_MODES]
            if invalid_modes:
                errors.append(f"content_modes 含非法值: {invalid_modes}（允许 {sorted(VALID_MODES)}）")
            default_mode = meta.get("default_mode")
            if default_mode not in modes:
                errors.append(f"default_mode ({default_mode!r}) 必须包含在 content_modes ({modes}) 中")

        schedule = meta.get("schedule_mode")
        if schedule not in VALID_SCHEDULES:
            errors.append(f"schedule_mode ({schedule!r}) 非法（允许 {sorted(VALID_SCHEDULES)}）")
        elif schedule == "shifts":
            shifts = meta.get("shifts")
            if not isinstance(shifts, dict) or not shifts:
                errors.append("schedule_mode=shifts 时，shifts 必须是非空映射")

        image_policy = meta.get("image_policy")
        if image_policy is not None and image_policy not in VALID_IMAGE_POLICIES:
            errors.append(
                f"image_policy ({image_policy!r}) 非法（允许 {list(VALID_IMAGE_POLICIES)}）"
            )

        deai_skills = meta.get("deai_skills")
        if deai_skills is not None:
            if not isinstance(deai_skills, list):
                errors.append("deai_skills 必须是数组，例如 [humanizer-zh, shuorenhua]")
            else:
                valid_names = {os.path.splitext(fn)[0] for fn in ALL_DEAI_FILES}
                bad_deai = [s for s in deai_skills if s not in valid_names]
                if bad_deai:
                    errors.append(f"deai_skills 含未知规范: {bad_deai}（允许 {sorted(valid_names)}）")

        tietu_cfg = meta.get("tietu")
        if isinstance(tietu_cfg, dict):
            if "title_max_len" in tietu_cfg:
                _check_positive_int(tietu_cfg["title_max_len"], "tietu.title_max_len", errors, max_cap=32)
            if "content_min_len" in tietu_cfg:
                _check_positive_int(tietu_cfg["content_min_len"], "tietu.content_min_len", errors)
            if "content_max_len" in tietu_cfg:
                _check_positive_int(tietu_cfg["content_max_len"], "tietu.content_max_len", errors)
            if (
                isinstance(tietu_cfg.get("content_min_len"), int)
                and isinstance(tietu_cfg.get("content_max_len"), int)
                and tietu_cfg["content_min_len"] > tietu_cfg["content_max_len"]
            ):
                errors.append("tietu.content_min_len 不能大于 tietu.content_max_len")
            if "min_paragraphs" in tietu_cfg:
                _check_positive_int(tietu_cfg["min_paragraphs"], "tietu.min_paragraphs", errors)
            if "max_images" in tietu_cfg:
                _check_positive_int(tietu_cfg["max_images"], "tietu.max_images", errors, max_cap=20)
            if "require_hashtags" in tietu_cfg and not isinstance(tietu_cfg["require_hashtags"], bool):
                errors.append("tietu.require_hashtags 必须是布尔值 true/false")

        art_cfg = meta.get("article")
        if isinstance(art_cfg, dict):
            if "title_max_len" in art_cfg:
                _check_positive_int(art_cfg["title_max_len"], "article.title_max_len", errors, max_cap=64)
            if "digest_max_len" in art_cfg:
                _check_positive_int(art_cfg["digest_max_len"], "article.digest_max_len", errors, max_cap=120)
            if "max_images" in art_cfg:
                _check_positive_int(art_cfg["max_images"], "article.max_images", errors, max_cap=20)

    return meta, errors


def _default_shifts(schedule_mode, shifts=None):
    if schedule_mode != "shifts":
        return {}
    if isinstance(shifts, dict) and shifts:
        return shifts
    return {
        "morning": {"label": "上午班 08:00", "batch_size": 2},
        "evening": {"label": "晚班 18:30", "batch_size": 2},
    }


def _render_tpl(text, mapping):
    out = text
    for k, v in mapping.items():
        out = out.replace("{{" + k + "}}", str(v))
    return out


class AccountStore:
    def __init__(self, paths=None, ops_dir=None):
        if paths is not None:
            self.paths = paths
        elif ops_dir is not None:
            self.paths = WorkspacePaths(ops_dir=ops_dir)
        else:
            self.paths = WorkspacePaths()
        self.ops_dir = self.paths.ops_dir
        self.accounts_dir = self.paths.accounts_dir
        self.shared_overrides_dir = self.paths.shared_overrides_dir

    def _safe_under(self, base_dir, *parts):
        base = os.path.realpath(base_dir)
        target = os.path.realpath(os.path.join(base_dir, *parts))
        if target != base and not target.startswith(base + os.sep):
            raise ValueError("非法路径：禁止访问目标目录之外的文件")
        return target

    def _safe_ops_path(self, *parts):
        return self._safe_under(self.ops_dir, *parts)

    def account_dir(self, account_id):
        aid = validate_account_id(account_id)
        return self._safe_ops_path("accounts", aid)

    def account_exists(self, account_id):
        try:
            aid = validate_account_id(account_id)
            profile = self._safe_ops_path("accounts", aid, "profile.md")
            return os.path.isfile(profile)
        except ValueError:
            return False

    def status(self):
        accounts = self.list_accounts()
        return "unconfigured" if not accounts else "configured"

    def resolve_account(self, account_id=None, bound_account=None):
        provided = (account_id or "").strip() if isinstance(account_id, str) else ""
        if bound_account:
            bound = validate_account_id(bound_account)
            if not self.account_exists(bound):
                raise ValueError(f"端点绑定账号不存在: {bound}")
            if provided:
                req_id = validate_account_id(provided)
                if req_id != bound:
                    raise ValueError(f"跨账号拦截：当前端点已锁定账号 {bound}，禁止操作 {req_id}")
            return bound
        if provided:
            aid = validate_account_id(provided)
            if not self.account_exists(aid):
                raise ValueError(f"账号不存在或缺少 profile.md: {aid}")
            return aid
        if not self.list_accounts():
            raise ValueError("当前尚未配置任何公众号；请先运行 `wechat-ops init` 填写模板后执行 `wechat-ops apply`，或调用 `upsert_account_config` 完成建档")
        raise ValueError("缺少必填参数 account_id；请先调用 list_accounts 查看已配置的公众号")

    def get_account_profile(self, account_id):
        aid = validate_account_id(account_id)
        path = self._safe_ops_path("accounts", aid, "profile.md")
        if not os.path.isfile(path):
            raise ValueError(f"账号不存在或缺少 profile.md: {aid}")
        raw = open(path, encoding="utf-8", errors="replace").read()
        meta, body = parse_frontmatter(raw)
        declared = meta.get("account_id")
        if declared is not None and str(declared).strip() != aid:
            raise ValueError(f"账号清单 account_id ({declared}) 与目录名 ({aid}) 不一致")
        meta.setdefault("account_id", aid)
        meta.setdefault("name", aid)
        meta.setdefault("description", meta.get("positioning", ""))
        meta.setdefault("content_modes", ["tietu"])
        meta.setdefault("default_mode", meta["content_modes"][0])
        meta.setdefault("schedule_mode", "adhoc")
        meta.setdefault("image_policy", "host_native")
        meta.setdefault("deai_skills", [os.path.splitext(fn)[0] for fn in ALL_DEAI_FILES])
        meta.setdefault("focus_regions", [])
        meta.setdefault("workflow_targets", [])
        meta.setdefault("collections", [])
        return meta, body, raw

    def get_account_meta(self, account_id):
        meta, _, _ = self.get_account_profile(account_id)
        return meta

    def list_accounts(self):
        if not os.path.isdir(self.accounts_dir):
            return []
        items = []
        for entry in sorted(os.listdir(self.accounts_dir)):
            if entry.startswith("."):
                continue
            full = os.path.join(self.accounts_dir, entry)
            if not os.path.isdir(full) or not ACCOUNT_ID_RE.match(entry):
                continue
            if not os.path.isfile(os.path.join(full, "profile.md")):
                continue
            try:
                meta = self.get_account_meta(entry)
                items.append(
                    {
                        "account_id": meta["account_id"],
                        "name": meta.get("name", entry),
                        "description": meta.get("description", ""),
                        "positioning": meta.get("positioning", ""),
                        "audience": meta.get("audience", ""),
                        "content_modes": meta.get("content_modes", []),
                        "default_mode": meta.get("default_mode", ""),
                        "schedule_mode": meta.get("schedule_mode", "adhoc"),
                        "shifts": meta.get("shifts", {}),
                        "image_policy": meta.get("image_policy", "host_native"),
                        "deai_skills": meta.get("deai_skills", []),
                        "focus_regions": meta.get("focus_regions", []),
                        "collections": meta.get("collections", []),
                    }
                )
            except Exception as exc:
                items.append({"account_id": entry, "name": entry, "error": str(exc)})
        return items

    def read_account_file(self, account_id, rel_path):
        aid = validate_account_id(account_id)
        path = self._safe_ops_path("accounts", aid, rel_path)
        if not os.path.isfile(path):
            return f"（账号 {aid} 的文件 {rel_path} 尚未创建）"
        return open(path, encoding="utf-8", errors="replace").read()

    def write_account_file(self, account_id, rel_path, content):
        aid = validate_account_id(account_id)
        if rel_path.startswith("logs/") or rel_path.startswith("logs" + os.sep):
            raise ValueError("安全拦截：禁止覆盖 logs/ 目录下的历史日志")
        path = self._safe_ops_path("accounts", aid, rel_path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
        return path

    def append_account_log(self, account_id, log_name, text):
        aid = validate_account_id(account_id)
        if log_name not in ALLOWED_LOGS:
            raise ValueError(f"不允许写入的日志文件: {log_name}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("追加内容不能为空")
        if len(text) > MAX_APPEND_CHARS:
            raise ValueError(f"追加内容超过 {MAX_APPEND_CHARS} 字上限")
        if not self.account_exists(aid):
            raise ValueError(f"账号不存在: {aid}")
        logs_dir = self._safe_ops_path("accounts", aid, "logs")
        os.makedirs(logs_dir, exist_ok=True)
        path = self._safe_ops_path("accounts", aid, "logs", log_name)
        if log_name.endswith(".tsv"):
            with open(path, "a", encoding="utf-8") as f:
                f.write(text.rstrip("\n") + "\n")
            return f"已追加到 [{aid}] logs/{log_name}"
        ts = now_str()
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n\n<!-- 追加于 {ts} 北京时间 -->\n{text.rstrip()}\n")
        return f"已追加到 [{aid}] logs/{log_name}（{ts}）"

    def read_shared_file(self, rel_path):
        """Layer 2 user global override wins over Layer 1 built-in shared asset."""
        override_path = self._safe_under(self.shared_overrides_dir, rel_path)
        if os.path.isfile(override_path):
            return open(override_path, encoding="utf-8", errors="replace").read(), "global_override"
        builtin_path = self._safe_under(BUILTIN_SHARED_DIR, rel_path)
        if os.path.isfile(builtin_path):
            return open(builtin_path, encoding="utf-8", errors="replace").read(), "builtin"
        raise ValueError(f"共享文件不存在: {rel_path}")

    def read_shared_skill(self, skill_name):
        rel = SHARED_SKILLS.get(skill_name)
        if not rel:
            raise ValueError(f"未知共享技能: {skill_name!r}，可选: {', '.join(sorted(SHARED_SKILLS))}")
        text, _ = self.read_shared_file(rel)
        return text

    def read_deai_skills(self, enabled_names=None):
        allowed = None
        if enabled_names is not None:
            allowed = {str(n).strip() for n in enabled_names if str(n).strip()}
        parts = []
        for fn in ALL_DEAI_FILES:
            short = os.path.splitext(fn)[0]
            if allowed is not None and short not in allowed:
                continue
            text, source = self.read_shared_file(os.path.join("deai", fn))
            parts.append(f"# {fn} (source={source})\n\n{text}")
        if not parts:
            return "（当前账号未启用任何去 AI 味规范）"
        return "\n\n---\n\n".join(parts)

    def get_effective_rules(self, account_id, skill_name=None):
        """Merge 3 layers: built-in shared -> global override -> account profile + style_overrides."""
        meta, _, _ = self.get_account_profile(account_id)
        aid = meta["account_id"]
        modes = meta.get("content_modes", ["tietu"])
        target_skill = skill_name
        if not target_skill:
            target_skill = "tietu_base" if "tietu" in modes else "article_base"
        rel = SHARED_SKILLS.get(target_skill)
        if not rel:
            raise ValueError(f"未知技能: {target_skill}")
        base_text, base_source = self.read_shared_file(rel)
        overrides_path = self._safe_ops_path("accounts", aid, "style_overrides.md")
        overrides_text = (
            open(overrides_path, encoding="utf-8", errors="replace").read()
            if os.path.isfile(overrides_path)
            else "（暂无单号 style_overrides.md）"
        )
        hard_params = {
            "account_id": aid,
            "name": meta.get("name", aid),
            "content_modes": modes,
            "image_policy": meta.get("image_policy", "host_native"),
            "deai_skills": meta.get("deai_skills", []),
            "tietu": meta.get("tietu", {}),
            "article": meta.get("article", {}),
            "forbidden_topics": meta.get("forbidden_topics", ""),
        }
        import json as _json

        return (
            f"# 生效规则视图：{meta.get('name', aid)}（`{aid}`）\n\n"
            "> 优先级声明（从高到低）：第 3 层单号 `profile.md` / `style_overrides.md` "
            "> 第 2 层用户全局覆写 > 第 1 层内置默认规范。如存在冲突，以更高层为准。\n\n"
            f"## A. 第 3 层硬参数（profile.md）\n\n```json\n{_json.dumps(hard_params, ensure_ascii=False, indent=2)}\n```\n\n"
            f"## B. 第 3 层软品味覆写（style_overrides.md，冲突最高优先级）\n\n{overrides_text.strip()}\n\n"
            f"## C. 基础规范（{target_skill}，来源={base_source}）\n\n{base_text.strip()}\n"
        )

    def upsert_account_config(self, config):
        """Idempotently create or update an account folder without overwriting logs/."""
        if not isinstance(config, dict):
            raise ValueError("配置必须是 JSON 对象")
        aid = validate_account_id(config.get("account_id", ""))
        preset = get_preset(config.get("preset", "general"))

        exists = self.account_exists(aid)
        prev_meta = self.get_account_meta(aid) if exists else {}

        name = str(config.get("name") or prev_meta.get("name") or "").strip()
        if not name:
            raise ValueError("name 不能为空")

        modes_raw = config.get("content_modes", prev_meta.get("content_modes", preset.get("default_content_modes", ["tietu"])))
        if isinstance(modes_raw, str):
            modes = [m.strip() for m in modes_raw.split(",") if m.strip()]
        elif isinstance(modes_raw, list):
            modes = [str(m).strip() for m in modes_raw if str(m).strip()]
        else:
            raise ValueError("content_modes 必须是数组或逗号分隔字符串")
        modes = list(dict.fromkeys(modes))
        if not modes or any(m not in VALID_MODES for m in modes):
            raise ValueError(f"content_modes 仅允许 {sorted(VALID_MODES)}，当前: {modes}")

        default_mode = str(config.get("default_mode") or prev_meta.get("default_mode") or modes[0]).strip()
        if default_mode not in modes:
            default_mode = modes[0]

        schedule_mode = str(
            config.get("schedule_mode")
            or prev_meta.get("schedule_mode")
            or preset.get("default_schedule_mode", "adhoc")
        ).strip()
        if schedule_mode not in VALID_SCHEDULES:
            raise ValueError(f"schedule_mode 仅允许 {sorted(VALID_SCHEDULES)}")

        image_policy = str(
            config.get("image_policy") or prev_meta.get("image_policy") or "host_native"
        ).strip()
        if image_policy not in VALID_IMAGE_POLICIES:
            raise ValueError(f"image_policy 仅允许 {list(VALID_IMAGE_POLICIES)}")

        tietu_defaults = dict(preset.get("tietu_defaults") or {})
        if isinstance(prev_meta.get("tietu"), dict):
            tietu_defaults.update(prev_meta["tietu"])
        if isinstance(config.get("tietu"), dict):
            tietu_defaults.update(config["tietu"])
        tietu_defaults.setdefault("title_max_len", 20)
        tietu_defaults.setdefault("content_min_len", 50)
        tietu_defaults.setdefault("content_max_len", 600)
        tietu_defaults.setdefault("min_paragraphs", 3)
        tietu_defaults.setdefault("require_hashtags", True)
        tietu_defaults.setdefault("max_images", 3)

        article_defaults = {"title_max_len": 64, "digest_max_len": 120, "max_images": 20}
        if isinstance(prev_meta.get("article"), dict):
            article_defaults.update(prev_meta["article"])
        if isinstance(config.get("article"), dict):
            article_defaults.update(config["article"])

        deai_skills = config.get(
            "deai_skills",
            prev_meta.get("deai_skills", [os.path.splitext(fn)[0] for fn in ALL_DEAI_FILES]),
        )
        focus_regions = config.get("focus_regions", prev_meta.get("focus_regions", []))
        if isinstance(focus_regions, str):
            focus_regions = [r.strip() for r in focus_regions.split(",") if r.strip()]
        collections = config.get("collections", prev_meta.get("collections", []))
        if isinstance(collections, str):
            collections = [c.strip() for c in collections.split(",") if c.strip()]
        workflow_targets = config.get(
            "workflow_targets",
            prev_meta.get("workflow_targets", self.paths.load_global_config().get("host_archetypes", ["muse"])),
        )
        if isinstance(workflow_targets, str):
            workflow_targets = [w.strip() for w in workflow_targets.split(",") if w.strip()]

        description = str(
            config.get("description")
            or prev_meta.get("description")
            or config.get("positioning")
            or preset.get("default_positioning", "")
        ).strip()
        positioning = str(
            config.get("positioning") or prev_meta.get("positioning") or description or preset.get("default_positioning", "")
        ).strip()
        audience = str(
            config.get("audience") or prev_meta.get("audience") or preset.get("default_audience", "")
        ).strip()
        persona = str(
            config.get("persona") or prev_meta.get("persona") or preset.get("default_persona", "")
        ).strip()
        forbidden = str(
            config.get("forbidden_topics")
            or prev_meta.get("forbidden_topics")
            or preset.get("default_forbidden_topics", "")
        ).strip()
        freshness_days = int(config.get("freshness_days") or preset.get("default_freshness_days", 7))
        shifts = _default_shifts(schedule_mode, config.get("shifts", prev_meta.get("shifts")))

        meta = {
            "account_id": aid,
            "name": name,
            "description": description,
            "positioning": positioning,
            "audience": audience,
            "persona": persona,
            "forbidden_topics": forbidden,
            "content_modes": modes,
            "default_mode": default_mode,
            "schedule_mode": schedule_mode,
            "shifts": shifts,
            "image_policy": image_policy,
            "deai_skills": deai_skills,
            "focus_regions": focus_regions,
            "workflow_targets": workflow_targets,
            "tietu": tietu_defaults,
            "article": article_defaults,
            "collections": collections,
        }

        created_date = today_str()
        target_dir = self.account_dir(aid)
        logs_dir = os.path.join(target_dir, "logs")
        os.makedirs(logs_dir, exist_ok=True)

        tpl_dir = os.path.join(BUILTIN_SHARED_DIR, "templates")
        sources_list = config.get("sources") if config.get("sources") is not None else preset.get("sources", [])
        noise_filters = config.get("noise_filters") if config.get("noise_filters") is not None else preset.get("noise_filters", [])
        mapping = {
            "account_id": aid,
            "name": name,
            "description": description,
            "positioning": positioning,
            "audience": audience,
            "persona": persona,
            "forbidden_topics": forbidden,
            "content_modes": "[" + ", ".join(modes) + "]",
            "default_mode": default_mode,
            "schedule_mode": schedule_mode,
            "shifts_block": "",
            "image_policy": image_policy,
            "deai_skills": "[" + ", ".join(deai_skills) + "]",
            "focus_regions": "[" + ", ".join(focus_regions) + "]",
            "workflow_targets": "[" + ", ".join(workflow_targets) + "]",
            "tietu_title_max_len": tietu_defaults["title_max_len"],
            "tietu_content_min_len": tietu_defaults["content_min_len"],
            "tietu_content_max_len": tietu_defaults["content_max_len"],
            "tietu_min_paragraphs": tietu_defaults["min_paragraphs"],
            "tietu_require_hashtags": format_scalar(bool(tietu_defaults["require_hashtags"])),
            "tietu_max_images": tietu_defaults["max_images"],
            "collections": "[" + ", ".join(str(c) for c in collections) + "]",
            "freshness_days": freshness_days,
            "sources_table": render_sources_table(sources_list),
            "noise_filters": render_noise_filters(noise_filters),
            "created_date": created_date,
        }

        # Render profile.md with canonical frontmatter serializer
        profile_tpl = open(os.path.join(tpl_dir, "profile.md"), encoding="utf-8").read()
        _, profile_body = parse_frontmatter(profile_tpl)
        profile_md = dump_frontmatter(meta, _render_tpl(profile_body, mapping))
        self.write_account_file(aid, "profile.md", profile_md)

        # Render manual.md (update if new or explicitly requested)
        manual_path = os.path.join(target_dir, "manual.md")
        if not os.path.isfile(manual_path) or config.get("overwrite_manual", False):
            manual_tpl = open(os.path.join(tpl_dir, "manual.md"), encoding="utf-8").read()
            self.write_account_file(aid, "manual.md", _render_tpl(manual_tpl, mapping))

        # Render sources.md (update if new or sources explicitly supplied)
        sources_path = os.path.join(target_dir, "sources.md")
        if not os.path.isfile(sources_path) or config.get("sources") is not None:
            sources_tpl = open(os.path.join(tpl_dir, "sources.md"), encoding="utf-8").read()
            self.write_account_file(aid, "sources.md", _render_tpl(sources_tpl, mapping))

        # Render style_overrides.md only if absent (preserve user customizations)
        overrides_path = os.path.join(target_dir, "style_overrides.md")
        if not os.path.isfile(overrides_path):
            ov_tpl = open(os.path.join(tpl_dir, "style_overrides.md"), encoding="utf-8").read()
            ov_rendered = _render_tpl(ov_tpl, mapping)
            hint = preset.get("cover_style_hint")
            if hint:
                ov_rendered = ov_rendered.replace(
                    "默认沿用内置 `tietu_base.md` 视觉规范。如需定制（例如：极简白底杂志风、暖色胶片实拍、禁用某类元素），直接替换本节内容。",
                    f"默认推荐方向（来自预设 `{preset['id']}`）：{hint}。如需调整，直接替换本节内容。",
                )
            self.write_account_file(aid, "style_overrides.md", ov_rendered)

        # Seed missing log files ONLY — never overwrite existing logs
        tpl_logs = os.path.join(tpl_dir, "logs")
        for fn in os.listdir(tpl_logs):
            dest = os.path.join(logs_dir, fn)
            if not os.path.isfile(dest):
                with open(os.path.join(tpl_logs, fn), encoding="utf-8") as sf:
                    with open(dest, "w", encoding="utf-8") as df:
                        df.write(sf.read())

        _, errors = validate_account_dir(target_dir, aid)
        if errors:
            raise ValueError("配置校验未通过：\n" + "\n".join(f"- {e}" for e in errors))

        return {"account_id": aid, "action": "updated" if exists else "created", "path": target_dir, "meta": meta}

    def validate_all(self, allow_empty=False):
        if not os.path.isdir(self.accounts_dir):
            return (True, [], {}) if allow_empty else (False, ["找不到账号目录"], {})
        entries = [
            e
            for e in sorted(os.listdir(self.accounts_dir))
            if not e.startswith(".") and os.path.isdir(os.path.join(self.accounts_dir, e))
        ]
        if not entries:
            return (True, [], {}) if allow_empty else (False, ["当前尚未配置任何公众号"], {})
        ok = True
        global_errors = []
        per_account = {}
        for aid in entries:
            meta, errs = validate_account_dir(os.path.join(self.accounts_dir, aid), aid)
            per_account[aid] = {"meta": meta, "errors": errs}
            if errs:
                ok = False
        return ok, global_errors, per_account

    def build_run_instructions(self, account_id, shift=None, host_archetype=None):
        meta, _, _ = self.get_account_profile(account_id)
        aid = meta["account_id"]
        name = meta.get("name", aid)
        modes = meta.get("content_modes", ["tietu"])
        default_mode = meta.get("default_mode", modes[0] if modes else "tietu")
        schedule_mode = meta.get("schedule_mode", "adhoc")
        shifts = meta.get("shifts") if isinstance(meta.get("shifts"), dict) else {}
        collections = meta.get("collections") if isinstance(meta.get("collections"), list) else []
        image_policy = meta.get("image_policy", "host_native")

        if schedule_mode == "shifts" and shifts:
            chosen_key = (shift or "").strip() or next(iter(shifts.keys()))
            shift_cfg = shifts.get(chosen_key) if isinstance(shifts.get(chosen_key), dict) else {}
            shift_label = shift_cfg.get("label", chosen_key)
            batch_size = shift_cfg.get("batch_size", "")
            batch_desc = f"，计划草稿数：{batch_size} 篇" if batch_size else ""
            run_desc = f"班次：{shift_label}{batch_desc}"
        elif schedule_mode == "weekly":
            run_desc = "节奏：周更模式（按运营手册周期执行）"
        else:
            run_desc = "节奏：按需触发模式"

        if image_policy == "manual_photo":
            img_line = "图片通道：优先使用人工实拍/自有图库素材（通过 `https://` 或本地路径传入），无素材时写入 `append_pending`。"
        elif host_archetype == "muse":
            img_line = (
                "图片通道（Muse 云主机）：若通过 `--stdio` 直接安装在 Muse 云主机内，使用宿主内置生图并直接传入云主机磁盘路径（`file://` 或绝对路径，零 Base64 膨胀）；"
                "若经远程 HTTP 端点连接，优先传 `https://` 直链或调用 `generate_image`（`asset://`）。"
            )
        elif host_archetype == "computer_use":
            img_line = (
                "图片通道（Gemini Computer Use / 本机授权）：无需公网 HTTPS 域名。"
                "可直接挂载本地 `--stdio` MCP，或直接调用一行确定性 CLI（`wechat-ops push-tietu` / `wechat-ops push-article`），"
                "传入本机磁盘绝对路径（`--image /abs/path/cover.png` 或 `file:///...`），像素 0 字节经过大模型上下文，零 Base64 膨胀。"
            )
        elif host_archetype in ("gemini", "cloud_remote") or (not host_archetype and image_policy == "server_generate"):
            img_line = (
                "图片通道（纯云端隔离沙盒，防 Base64 超限）：调用服务端 `generate_image` 获取 `asset://...` 短句柄，"
                "再将 `asset://...` 传入推送工具；禁止把大图序列化成 Base64 塞进对话参数。"
            )
        elif host_archetype == "local_agent" or (not host_archetype and image_policy == "local_file"):
            img_line = (
                "图片通道（本地 `--stdio`）：直接传入本地磁盘图片绝对路径或 `file:///...`，"
                "像素数据不经大模型上下文；如切换至远程 HTTP 端点，改用 `asset://` 或 `https://`。"
            )
        else:
            img_line = "图片通道：使用宿主内置生图能力生成封面，优先传 `https://` 图片直链或由宿主透传；遇长度限制立即改用 `generate_image`（`asset://`）。"

        mode_tools = []
        if "tietu" in modes:
            mode_tools.append("贴图（newspic）走 `push_wechat_tietu`")
        if "article" in modes:
            mode_tools.append("长图文（news）走 `push_wechat_article`")
        tool_summary = "；".join(mode_tools) or "按账号配置执行"
        col_line = (
            f"固定合集：{', '.join(str(c) for c in collections)}（按手册规则归类，非匹配不硬塞）。"
            if collections
            else "固定合集：无（按手册人工决定）。"
        )

        return f"""你是公众号「{name}」（account_id: `{aid}`）的内容运营助手。
{run_desc}
允许形态：{' / '.join(modes)}（默认：{default_mode}）。工具分工：{tool_summary}。
{img_line}
红线：只建草稿，绝不发表，绝不删除草稿。所有账号工具均须绑定 `account_id="{aid}"`。

执行顺序（不可跳步）：
1. 读取生效规则与状态：调用 `get_effective_rules`、`get_operations_manual`、`get_source_rules`、`get_daily_log`、`get_analysis_log`、`get_topic_pool`，并按需读 `get_deai_skills` 与 `get_shared_skill(name="ops_methodology")`。冲突时以 `style_overrides.md` 与 `profile.md` 为最高优先级。
2. 防重复核对：检查 `daily_log.md` 当日/本批次是否已推送或已导出。足额则立即停手汇报。
3. 三段复盘：基于 `analysis_log.md` 最新快照做复盘（无快照注明「尚无快照」，绝不编造数据）。
4. 选题筛选：按 `sources.md` 与三条门槛筛选，每篇写清「读者看完能带走什么」。
5. 创作与质检：遵守硬参数与 `style_overrides.md` 软品味，过已启用的去 AI 味规范与事实核对。
6. 配图与推送：按上述图片通道准备图片并调用对应推送工具（{tool_summary}），逐篇核对返回的公众号名称、`account_id` 与 `media_id`（或 L0/L1 返回的 `outbox job_id`）。结果不确定时禁止盲目重试，先用 `list_wechat_drafts` 只读核实。
7. 追加留痕：调用 `append_daily_log`、`append_analysis_log`、`append_topic_pool`（必要时 `append_pending`）。
8. 中文汇报：复盘摘要、本批产出（标题/形态/信源/`media_id`或`job_id`）、待用户手动事项（审稿、标签标蓝、AI声明、合集、手动发表或 IP 加白后补推）与下一轮观察变量。

{col_line}
拿不准的选题或红线疑问写入 `append_pending` 并停下来问用户，不硬做。"""
