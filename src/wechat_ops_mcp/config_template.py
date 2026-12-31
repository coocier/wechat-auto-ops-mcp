"""Declarative YAML/JSON config template loader, validator, initializer & applier (stdlib only)."""
import json
import os
import re

from .account_store import (
    ALL_DEAI_FILES,
    AccountStore,
    VALID_MODES,
    VALID_SCHEDULES,
    validate_account_id,
)
from .doctor import run_doctor
from .frontmatter import _parse_scalar, _split_kv, _strip_comment
from .paths import (
    BUILTIN_TEMPLATES_DIR,
    VALID_HOST_ARCHETYPES,
    VALID_IMAGE_POLICIES,
    VALID_INFRA_TIERS,
)
from .presets import list_presets
from .workflow_compiler import compile_workflows

DEFAULT_CONFIG_FILENAME = "wechat-ops.yaml"

SECRET_KEY_NAMES = {
    "secret",
    "appsecret",
    "app_secret",
    "api_key",
    "apikey",
    "relay_token",
    "password",
}

PLACEHOLDER_MARKERS = (
    "replace_with_",
    "your_",
    "wx_example",
    "wx000000",
    "mcp.example.com",
    "wx-relay.example.com",
)


class ConfigValidationError(ValueError):
    """Raised when declarative config fails pre-flight validation."""

    def __init__(self, errors, warnings=None):
        self.errors = list(errors)
        self.warnings = list(warnings or [])
        msg = "配置校验未通过：\n" + "\n".join(f"- {e}" for e in self.errors)
        super().__init__(msg)


def is_placeholder_value(val):
    if val is None:
        return True
    s = str(val).strip()
    if not s:
        return True
    low = s.lower()
    return any(marker in low for marker in PLACEHOLDER_MARKERS)


def _split_inline_kv_for_list_item(item_raw, line_no):
    """Detect whether a sequence item starts an inline mapping like `account_id: foo`."""
    in_single = False
    in_double = False
    for idx, ch in enumerate(item_raw):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(item_raw) or item_raw[idx + 1].isspace():
                key = item_raw[:idx].strip()
                val_raw = item_raw[idx + 1 :].strip()
                if not key:
                    raise ValueError(f"YAML 第 {line_no} 行 key 不能为空：{item_raw!r}")
                return key, val_raw
    return None


def parse_yaml_document(text):
    """Parse a clean YAML 1.2 subset (nested maps, block lists, list-of-maps, comments) without PyYAML."""
    tokens = []
    for line_no, raw_line in enumerate(text.splitlines(), 1):
        cleaned = _strip_comment(raw_line)
        if not cleaned.strip():
            continue
        leading = cleaned[: len(cleaned) - len(cleaned.lstrip(" \t"))]
        if "\t" in leading:
            raise ValueError(f"YAML 第 {line_no} 行不允许使用 Tab 缩进，请改为空格：{raw_line!r}")
        indent = len(leading)
        tokens.append((line_no, indent, cleaned[indent:]))

    if not tokens:
        return {}

    def parse_block(idx, min_indent):
        if idx >= len(tokens):
            return {}, idx
        line_no, first_indent, first_content = tokens[idx]
        if first_indent < min_indent:
            return {}, idx
        if first_content.startswith("- ") or first_content == "-":
            return parse_list(idx, first_indent)
        return parse_map(idx, first_indent)

    def parse_list(idx, list_indent):
        items = []
        while idx < len(tokens):
            line_no, ind, content = tokens[idx]
            if ind < list_indent:
                break
            if ind != list_indent:
                raise ValueError(f"YAML 第 {line_no} 行缩进异常：{content!r}")
            if not (content.startswith("- ") or content == "-"):
                break
            item_raw = content[1:].strip()
            if not item_raw:
                if idx + 1 < len(tokens) and tokens[idx + 1][1] > ind:
                    sub, idx = parse_block(idx + 1, tokens[idx + 1][1])
                    items.append(sub)
                else:
                    items.append(None)
                    idx += 1
                continue

            inline_kv = _split_inline_kv_for_list_item(item_raw, line_no)
            if inline_kv is not None:
                key, val_raw = inline_kv
                obj = {}
                next_idx = idx + 1
                if val_raw:
                    obj[key] = _parse_scalar(val_raw)
                elif next_idx < len(tokens) and tokens[next_idx][1] > ind:
                    sub, next_idx = parse_block(next_idx, tokens[next_idx][1])
                    obj[key] = sub
                else:
                    obj[key] = {}

                # Continue parsing sibling keys indented deeper than the `-` marker
                if next_idx < len(tokens) and tokens[next_idx][1] > ind:
                    sib_indent = tokens[next_idx][1]
                    rest, next_idx = parse_map(next_idx, sib_indent)
                    obj.update(rest)
                items.append(obj)
                idx = next_idx
            else:
                items.append(_parse_scalar(item_raw))
                idx += 1
        return items, idx

    def parse_map(idx, map_indent):
        obj = {}
        while idx < len(tokens):
            line_no, ind, content = tokens[idx]
            if ind < map_indent:
                break
            if ind != map_indent:
                raise ValueError(f"YAML 第 {line_no} 行缩进异常：{content!r}")
            if content.startswith("- ") or content == "-":
                break
            try:
                key, val_raw = _split_kv(content)
            except ValueError as exc:
                raise ValueError(f"YAML 第 {line_no} 行解析失败：{exc}")
            if not key:
                raise ValueError(f"YAML 第 {line_no} 行 key 不能为空：{content!r}")
            if val_raw:
                obj[key] = _parse_scalar(val_raw)
                idx += 1
            else:
                if idx + 1 < len(tokens) and tokens[idx + 1][1] > ind:
                    next_ind = tokens[idx + 1][1]
                    next_content = tokens[idx + 1][2]
                    if next_content.startswith("- ") or next_content == "-":
                        sub, idx = parse_list(idx + 1, next_ind)
                    else:
                        sub, idx = parse_map(idx + 1, next_ind)
                    obj[key] = sub
                else:
                    obj[key] = {}
                    idx += 1
        return obj, idx

    result, end_idx = parse_block(0, 0)
    if end_idx != len(tokens):
        bad_line, _, bad_content = tokens[end_idx]
        raise ValueError(f"YAML 第 {bad_line} 行存在无法解析的缩进：{bad_content!r}")
    return result


def load_config_file(config_path):
    """Load a YAML (.yaml/.yml) or JSON (.json) declarative config document."""
    expanded = os.path.abspath(os.path.expanduser(config_path))
    if not os.path.isfile(expanded):
        raise FileNotFoundError(f"找不到配置文件：{expanded}（可先运行 `wechat-ops init` 生成模板）")
    with open(expanded, encoding="utf-8") as f:
        raw = f.read()
    ext = os.path.splitext(expanded)[1].lower()
    if ext == ".json":
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON 第 {exc.lineno} 行解析失败：{exc.msg}")
    else:
        doc = parse_yaml_document(raw)
    if not isinstance(doc, dict):
        raise ValueError("配置文件顶层必须是键值对象")
    return doc


def _scan_secret_leaks(obj, prefix, errors):
    if isinstance(obj, dict):
        for key, val in obj.items():
            key_str = str(key).strip()
            path = f"{prefix}.{key_str}" if prefix else key_str
            if key_str.lower() in SECRET_KEY_NAMES and val not in (None, "", [], {}):
                errors.append(
                    f"安全拦截：配置项 `{path}` 不能写入密钥字段，请改用 `wechat-ops set-secret` "
                    "或写入 `0600` 权限的 `secrets/mcp_accounts.json`"
                )
            _scan_secret_leaks(val, path, errors)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _scan_secret_leaks(item, f"{prefix}[{idx}]", errors)


def _check_pos_int(val, field_name, errors, max_cap=None):
    if not isinstance(val, int) or isinstance(val, bool) or val <= 0:
        errors.append(f"{field_name} 必须是正整数，当前值：{val!r}")
        return
    if max_cap is not None and val > max_cap:
        errors.append(f"{field_name} ({val}) 超过微信接口上限 {max_cap}")


def _normalize_accounts_list(raw_accounts, errors):
    if isinstance(raw_accounts, list):
        return raw_accounts
    if isinstance(raw_accounts, dict):
        normalized = []
        for aid, cfg in raw_accounts.items():
            if not isinstance(cfg, dict):
                errors.append(f"accounts.{aid} 必须是对象")
                continue
            item = dict(cfg)
            item.setdefault("account_id", str(aid))
            normalized.append(item)
        return normalized
    errors.append("accounts 必须是非空数组（推荐）或按 account_id 索引的对象")
    return []


def validate_config_doc(doc):
    """Validate declarative config in one pass (Shift Left). Returns (errors, warnings)."""
    errors = []
    warnings = []
    if not isinstance(doc, dict):
        return ["配置文件顶层必须是键值对象"], warnings

    _scan_secret_leaks(doc, "", errors)

    graw = doc.get("global")
    if not isinstance(graw, dict):
        errors.append("缺少 `global` 对象配置节")
        graw = {}

    tier = str(graw.get("infra_tier") or "").strip()
    if tier not in VALID_INFRA_TIERS:
        errors.append(
            f"global.infra_tier ({tier!r}) 非法，可选值：{', '.join(VALID_INFRA_TIERS)}"
        )

    arch_raw = graw.get("host_archetypes")
    if isinstance(arch_raw, str):
        archetypes = [a.strip() for a in arch_raw.split(",") if a.strip()]
    elif isinstance(arch_raw, list):
        archetypes = [str(a).strip() for a in arch_raw if str(a).strip()]
    else:
        archetypes = []
    if not archetypes:
        errors.append(
            f"global.host_archetypes 不能为空，可选值：{', '.join(VALID_HOST_ARCHETYPES)}"
        )
    else:
        bad_arch = [a for a in archetypes if a not in VALID_HOST_ARCHETYPES]
        if bad_arch:
            errors.append(
                f"global.host_archetypes 含非法值：{bad_arch}，可选值：{', '.join(VALID_HOST_ARCHETYPES)}"
            )

    base_url = str(graw.get("base_url") or "").strip()
    wx_api_base = str(graw.get("wechat_api_base") or "https://api.weixin.qq.com").strip()
    wx_proxy_url = str(graw.get("wechat_proxy_url") or "").strip()
    ssh_bridge = graw.get("ssh_bridge") if isinstance(graw.get("ssh_bridge"), dict) else {}

    if tier == "L2_proxy" and is_placeholder_value(wx_proxy_url):
        errors.append("global.infra_tier=L2_proxy 时，必须填写有效的 global.wechat_proxy_url")
    if tier == "L3_ssh_bridge":
        if is_placeholder_value(ssh_bridge.get("host")):
            errors.append("global.infra_tier=L3_ssh_bridge 时，必须填写有效的 global.ssh_bridge.host")
        if "port" in ssh_bridge and ssh_bridge["port"] not in (None, ""):
            _check_pos_int(ssh_bridge["port"], "global.ssh_bridge.port", errors, max_cap=65535)
    if tier == "L3_relay":
        if is_placeholder_value(wx_api_base) or wx_api_base.rstrip("/") == "https://api.weixin.qq.com":
            errors.append("global.infra_tier=L3_relay 时，必须将 global.wechat_api_base 改为你的中转域名")

    needs_https = tier == "L3_cloud_direct" or any(a in ("gemini", "cloud_remote") for a in archetypes)
    if needs_https and is_placeholder_value(base_url):
        warnings.append(
            "当前选择了纯云端沙盒（gemini / cloud_remote）或 L3_cloud_direct，建议在 global.base_url 填入你的公网 HTTPS 域名。"
        )

    ig = graw.get("image_gen")
    ig_enabled = False
    if ig is not None:
        if not isinstance(ig, dict):
            errors.append("global.image_gen 必须是对象")
        else:
            ig_enabled = bool(ig.get("enabled", False))
            if ig_enabled:
                default_prov = str(ig.get("default_provider") or "").strip()
                provs = ig.get("providers") if isinstance(ig.get("providers"), dict) else {}
                if not default_prov or default_prov not in provs:
                    errors.append(
                        "global.image_gen.enabled=true 时，default_provider 必须非空且存在于 providers 中"
                    )
                for pname, pcfg in provs.items():
                    if not isinstance(pcfg, dict):
                        errors.append(f"global.image_gen.providers.{pname} 必须是对象")
                        continue
                    ptype = str(pcfg.get("type") or "").strip()
                    if ptype not in ("openai_compat", "gemini"):
                        errors.append(
                            f"global.image_gen.providers.{pname}.type ({ptype!r}) 非法，可选值：openai_compat, gemini"
                        )
                    if not str(pcfg.get("base_url") or "").strip():
                        errors.append(f"global.image_gen.providers.{pname}.base_url 不能为空")
                    if not str(pcfg.get("model") or "").strip():
                        errors.append(f"global.image_gen.providers.{pname}.model 不能为空")

    raw_accounts = doc.get("accounts")
    accounts = _normalize_accounts_list(raw_accounts, errors)
    if not accounts:
        errors.append("accounts 至少需要配置 1 个公众号")

    valid_presets = [p["id"] for p in list_presets()]
    valid_deai = {os.path.splitext(fn)[0] for fn in ALL_DEAI_FILES}
    seen_ids = set()

    for idx, acct in enumerate(accounts):
        label = f"accounts[{idx}]"
        if not isinstance(acct, dict):
            errors.append(f"{label} 必须是对象")
            continue

        aid_raw = acct.get("account_id")
        try:
            aid = validate_account_id(aid_raw if isinstance(aid_raw, str) else "")
        except ValueError as exc:
            errors.append(f"{label}.account_id 非法：{exc}")
            aid = ""
        if aid:
            label = f"accounts[{aid}]"
            if aid in seen_ids:
                errors.append(f"{label} account_id 重复：{aid}")
            seen_ids.add(aid)

        name = str(acct.get("name") or "").strip()
        if not name:
            errors.append(f"{label}.name 不能为空")

        preset = str(acct.get("preset") or "general").strip().lower()
        if preset not in valid_presets:
            errors.append(f"{label}.preset ({preset!r}) 非法，可选值：{', '.join(valid_presets)}")

        modes_raw = acct.get("content_modes")
        if modes_raw is not None:
            if isinstance(modes_raw, str):
                modes = [m.strip() for m in modes_raw.split(",") if m.strip()]
            elif isinstance(modes_raw, list):
                modes = [str(m).strip() for m in modes_raw if str(m).strip()]
            else:
                modes = []
            if not modes:
                errors.append(f"{label}.content_modes 不能为空，可选值：{', '.join(sorted(VALID_MODES))}")
            else:
                bad_modes = [m for m in modes if m not in VALID_MODES]
                if bad_modes:
                    errors.append(
                        f"{label}.content_modes 含非法值：{bad_modes}，可选值：{', '.join(sorted(VALID_MODES))}"
                    )
                default_mode = acct.get("default_mode")
                if default_mode and str(default_mode).strip() not in modes:
                    errors.append(
                        f"{label}.default_mode ({default_mode!r}) 必须包含在 content_modes ({modes}) 中"
                    )

        sched = acct.get("schedule_mode")
        if sched is not None:
            sched_str = str(sched).strip()
            if sched_str not in VALID_SCHEDULES:
                errors.append(
                    f"{label}.schedule_mode ({sched_str!r}) 非法，可选值：{', '.join(sorted(VALID_SCHEDULES))}"
                )
            elif sched_str == "shifts" and "shifts" in acct:
                shifts = acct.get("shifts")
                if not isinstance(shifts, dict) or not shifts:
                    errors.append(f"{label}.shifts 在 schedule_mode=shifts 时必须是非空映射")

        img_policy = acct.get("image_policy")
        if img_policy is not None:
            ip_str = str(img_policy).strip()
            if ip_str not in VALID_IMAGE_POLICIES:
                errors.append(
                    f"{label}.image_policy ({ip_str!r}) 非法，可选值：{', '.join(VALID_IMAGE_POLICIES)}"
                )
            elif ip_str == "server_generate" and not ig_enabled:
                warnings.append(
                    f"{label}.image_policy=server_generate，但 global.image_gen.enabled 为 false；生成图片前请启用并录入 API Key。"
                )

        deai = acct.get("deai_skills")
        if deai is not None:
            if not isinstance(deai, list):
                errors.append(f"{label}.deai_skills 必须是数组，可选值：{', '.join(sorted(valid_deai))}")
            else:
                bad_deai = [s for s in deai if str(s).strip() not in valid_deai]
                if bad_deai:
                    errors.append(
                        f"{label}.deai_skills 含未知规范：{bad_deai}，可选值：{', '.join(sorted(valid_deai))}"
                    )

        freshness = acct.get("freshness_days")
        if freshness is not None:
            _check_pos_int(freshness, f"{label}.freshness_days", errors)

        tietu = acct.get("tietu")
        if tietu is not None:
            if not isinstance(tietu, dict):
                errors.append(f"{label}.tietu 必须是对象")
            else:
                if "title_max_len" in tietu:
                    _check_pos_int(tietu["title_max_len"], f"{label}.tietu.title_max_len", errors, max_cap=32)
                if "content_min_len" in tietu:
                    _check_pos_int(tietu["content_min_len"], f"{label}.tietu.content_min_len", errors)
                if "content_max_len" in tietu:
                    _check_pos_int(tietu["content_max_len"], f"{label}.tietu.content_max_len", errors)
                if (
                    isinstance(tietu.get("content_min_len"), int)
                    and isinstance(tietu.get("content_max_len"), int)
                    and tietu["content_min_len"] > tietu["content_max_len"]
                ):
                    errors.append(f"{label}.tietu.content_min_len 不能大于 content_max_len")
                if "min_paragraphs" in tietu:
                    _check_pos_int(tietu["min_paragraphs"], f"{label}.tietu.min_paragraphs", errors)
                if "max_images" in tietu:
                    _check_pos_int(tietu["max_images"], f"{label}.tietu.max_images", errors, max_cap=20)
                if "require_hashtags" in tietu and not isinstance(tietu["require_hashtags"], bool):
                    errors.append(f"{label}.tietu.require_hashtags 必须是布尔值 true/false")

        art = acct.get("article")
        if art is not None:
            if not isinstance(art, dict):
                errors.append(f"{label}.article 必须是对象")
            else:
                if "title_max_len" in art:
                    _check_pos_int(art["title_max_len"], f"{label}.article.title_max_len", errors, max_cap=64)
                if "digest_max_len" in art:
                    _check_pos_int(art["digest_max_len"], f"{label}.article.digest_max_len", errors, max_cap=120)
                if "max_images" in art:
                    _check_pos_int(art["max_images"], f"{label}.article.max_images", errors, max_cap=20)

        sources = acct.get("sources")
        if sources is not None:
            if not isinstance(sources, list):
                errors.append(f"{label}.sources 必须是数组")
            else:
                for s_idx, src in enumerate(sources):
                    if isinstance(src, str):
                        if not src.strip():
                            errors.append(f"{label}.sources[{s_idx}] 不能为空字符串")
                    elif isinstance(src, dict):
                        if not (str(src.get("name") or "").strip() or str(src.get("url") or "").strip()):
                            errors.append(f"{label}.sources[{s_idx}] 至少需要填写 name 或 url")
                    else:
                        errors.append(f"{label}.sources[{s_idx}] 必须是字符串或对象")

    return errors, warnings


def _build_global_config(graw, existing_gcfg):
    merged = dict(existing_gcfg)
    merged["infra_tier"] = str(graw.get("infra_tier") or existing_gcfg.get("infra_tier", "L0_local_export")).strip()
    arch_raw = graw.get("host_archetypes")
    if isinstance(arch_raw, str):
        merged["host_archetypes"] = [a.strip() for a in arch_raw.split(",") if a.strip()]
    elif isinstance(arch_raw, list):
        merged["host_archetypes"] = [str(a).strip() for a in arch_raw if str(a).strip()]
    if "base_url" in graw:
        merged["base_url"] = str(graw.get("base_url") or "").strip()
    if "wechat_api_base" in graw:
        merged["wechat_api_base"] = str(graw.get("wechat_api_base") or "https://api.weixin.qq.com").strip()
    if "wechat_proxy_url" in graw:
        merged["wechat_proxy_url"] = str(graw.get("wechat_proxy_url") or "").strip()

    sb = dict(existing_gcfg.get("ssh_bridge") or {})
    if isinstance(graw.get("ssh_bridge"), dict):
        sb.update(graw["ssh_bridge"])
        if sb.get("port") in (None, ""):
            sb["port"] = 22
    merged["ssh_bridge"] = sb

    ig = dict(existing_gcfg.get("image_gen") or {"enabled": False, "default_provider": "", "providers": {}})
    if isinstance(graw.get("image_gen"), dict):
        ig.update(graw["image_gen"])
        ig["enabled"] = bool(ig.get("enabled", False))
        if not isinstance(ig.get("providers"), dict):
            ig["providers"] = {}
    merged["image_gen"] = ig
    return merged


def init_config_workspace(paths, output_path=None, force=False):
    """Copy desensitized YAML config template and 0600 secrets placeholder template."""
    paths.ensure_dirs()
    target_cfg = os.path.abspath(
        os.path.expanduser(output_path or os.path.join(paths.home_dir, DEFAULT_CONFIG_FILENAME))
    )
    os.makedirs(os.path.dirname(target_cfg), exist_ok=True)

    cfg_tpl_src = os.path.join(BUILTIN_TEMPLATES_DIR, "wechat-ops.example.yaml")
    sec_tpl_src = os.path.join(BUILTIN_TEMPLATES_DIR, "secrets.example.json")

    if os.path.isfile(target_cfg) and not force:
        cfg_action = "exists"
    else:
        cfg_action = "overwritten" if os.path.isfile(target_cfg) else "created"
        with open(cfg_tpl_src, encoding="utf-8") as sf:
            with open(target_cfg, "w", encoding="utf-8") as df:
                df.write(sf.read())

    # Never overwrite an existing secrets file
    if os.path.isfile(paths.secrets_file):
        sec_action = "exists"
    else:
        sec_action = "created"
        with open(sec_tpl_src, encoding="utf-8") as sf:
            sec_data = json.load(sf)
        paths.save_secrets(sec_data)

    return {
        "config_path": target_cfg,
        "config_action": cfg_action,
        "secrets_path": paths.secrets_file,
        "secrets_action": sec_action,
        "home_dir": paths.home_dir,
    }


def apply_config_file(config_path, paths, dry_run=False, offline=False):
    """Validate and idempotently apply a declarative config file."""
    resolved_path = os.path.abspath(os.path.expanduser(config_path))
    doc = load_config_file(resolved_path)
    errors, warnings = validate_config_doc(doc)
    if errors:
        raise ConfigValidationError(errors, warnings)

    existing_gcfg = paths.load_global_config()
    gcfg = _build_global_config(doc["global"], existing_gcfg)
    raw_accounts = _normalize_accounts_list(doc["accounts"], [])
    store = AccountStore(paths=paths)

    plan = []
    for acct in raw_accounts:
        aid = validate_account_id(acct["account_id"])
        cfg = dict(acct)
        cfg["account_id"] = aid
        cfg.setdefault("workflow_targets", gcfg["host_archetypes"])
        action = "update" if store.account_exists(aid) else "create"
        plan.append({"account_id": aid, "name": cfg.get("name", aid), "action": action, "config": cfg})

    if dry_run:
        return {
            "dry_run": True,
            "config_path": resolved_path,
            "global_config": gcfg,
            "accounts": [{"account_id": p["account_id"], "name": p["name"], "action": p["action"]} for p in plan],
            "warnings": warnings,
        }

    paths.save_global_config(gcfg)
    results = []
    for p in plan:
        res = store.upsert_account_config(p["config"])
        results.append({"account_id": res["account_id"], "name": p["name"], "action": res["action"], "path": res["path"]})

    wf = compile_workflows(store, paths)
    report = run_doctor(paths, offline=offline, check_rules=True)
    return {
        "dry_run": False,
        "config_path": resolved_path,
        "global_config": gcfg,
        "accounts": results,
        "warnings": warnings,
        "workflows": wf,
        "doctor": report,
    }
