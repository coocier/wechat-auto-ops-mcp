"""3-layer rule customization, diff-learning, snapshot rollback & bloat audit (stdlib only)."""
import difflib
import os
import re
import secrets
import shutil
import time

from .account_store import validate_account_dir, validate_account_id
from .frontmatter import dump_frontmatter, parse_frontmatter
from .paths import now_str

MAX_STYLE_BYTES = 4096
MAX_STYLE_BULLETS = 25
MAX_EXAMPLES = 3

STYLE_SLOTS = (
    "封面风格覆写",
    "标题偏好覆写",
    "正文语气覆写",
    "正反对比范例（最多3组）",
)

CHANGELOG_HEADER = "timestamp\tsnapshot_id\ttarget\taction\treason\tverify_metric\n"


def _replace_section(md_text, heading, new_body):
    pattern = re.compile(rf"(^##\s+{re.escape(heading)}\s*\n)(.*?)(?=^##\s+|\Z)", re.MULTILINE | re.DOTALL)
    clean_body = new_body.strip() + "\n\n"
    if pattern.search(md_text):
        return pattern.sub(lambda m: m.group(1) + "\n" + clean_body, md_text, count=1)
    return md_text.rstrip() + f"\n\n## {heading}\n\n{clean_body}"


def _extract_section(md_text, heading):
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*\n(.*?)(?=^##\s+|\Z)", re.MULTILINE | re.DOTALL)
    m = pattern.search(md_text)
    return m.group(1).strip() if m else ""


def _parse_examples(section_body):
    blocks = re.split(r"(?m)^###\s+范例\s*\d+[^\n]*\n", section_body)
    items = []
    for b in blocks[1:]:
        cleaned = b.strip()
        if cleaned:
            items.append(cleaned)
    return items


def _format_examples(examples):
    if not examples:
        return "<!-- 暂无范例 -->"
    trimmed = examples[-MAX_EXAMPLES:]
    parts = ["> 用于 `learn_from_edit` 自动沉淀高信号修改样本。超过 3 组时自动淘汰最早一组，控制上下文体积。"]
    for idx, ex in enumerate(trimmed, 1):
        parts.append(f"### 范例 {idx}\n\n{ex.strip()}")
    return "\n\n".join(parts)


class RuleManager:
    def __init__(self, store):
        self.store = store

    def _history_dir(self, account_id):
        aid = validate_account_id(account_id)
        d = os.path.join(self.store.account_dir(aid), ".history")
        os.makedirs(d, exist_ok=True)
        return d

    def _snapshot(self, account_id, filename):
        aid = validate_account_id(account_id)
        src = os.path.join(self.store.account_dir(aid), filename)
        if not os.path.isfile(src):
            return ""
        stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime(time.time() + 8 * 3600))
        snap_id = f"{stamp}_{secrets.token_hex(2)}_{filename}"
        dest = os.path.join(self._history_dir(aid), snap_id)
        shutil.copy2(src, dest)
        return snap_id

    def _append_changelog(self, account_id, snap_id, target, action, reason="", verify_metric=""):
        aid = validate_account_id(account_id)
        log_path = os.path.join(self.store.account_dir(aid), "logs", "rule_changelog.tsv")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        if not os.path.isfile(log_path):
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(CHANGELOG_HEADER)

        def clean(s):
            return str(s or "").replace("\t", " ").replace("\n", " ").replace("\r", " ").strip()

        row = f"{now_str()}\t{clean(snap_id)}\t{clean(target)}\t{clean(action)}\t{clean(reason)}\t{clean(verify_metric)}"
        self.store.append_account_log(aid, "rule_changelog.tsv", row)

    def apply_rule_update(self, account_id, target, updates, reason="", verify_metric=""):
        """Update profile hard params or named style_overrides slots with snapshot & validation."""
        aid = validate_account_id(account_id)
        if not self.store.account_exists(aid):
            raise ValueError(f"账号不存在: {aid}")
        adir = self.store.account_dir(aid)

        if target == "profile_params":
            if not isinstance(updates, dict) or not updates:
                raise ValueError("profile_params 的 updates 必须是非空 JSON 对象")
            snap_id = self._snapshot(aid, "profile.md")
            raw = self.store.read_account_file(aid, "profile.md")
            meta, body = parse_frontmatter(raw)
            allowed_top = {
                "description",
                "positioning",
                "audience",
                "persona",
                "forbidden_topics",
                "image_policy",
                "deai_skills",
                "focus_regions",
                "collections",
                "workflow_targets",
                "tietu",
                "article",
                "shifts",
                "schedule_mode",
                "content_modes",
                "default_mode",
            }
            for k, v in updates.items():
                if k in ("tietu", "article") and isinstance(v, dict):
                    merged = dict(meta.get(k) or {})
                    merged.update(v)
                    meta[k] = merged
                elif "." in k:
                    top, sub = k.split(".", 1)
                    if top not in ("tietu", "article"):
                        raise ValueError(f"不允许修改嵌套字段: {k}")
                    merged = dict(meta.get(top) or {})
                    merged[sub] = v
                    meta[top] = merged
                elif k in allowed_top:
                    meta[k] = v
                else:
                    raise ValueError(f"不允许通过 apply_rule_update 修改字段: {k}")

            new_content = dump_frontmatter(meta, body)
            self.store.write_account_file(aid, "profile.md", new_content)
            _, errors = validate_account_dir(adir, aid)
            if errors:
                # Auto-rollback on schema error
                if snap_id:
                    shutil.copy2(os.path.join(self._history_dir(aid), snap_id), os.path.join(adir, "profile.md"))
                raise ValueError("更新后校验失败，已自动回滚：\n" + "\n".join(f"- {e}" for e in errors))
            self._append_changelog(aid, snap_id, "profile.md", "update_params", reason, verify_metric)
            return {"account_id": aid, "target": "profile.md", "snapshot_id": snap_id, "updated_keys": list(updates.keys())}

        if target == "style_overrides":
            if not isinstance(updates, dict) or not updates:
                raise ValueError("style_overrides 的 updates 必须是 {槽位名: 新内容} 对象")
            snap_id = self._snapshot(aid, "style_overrides.md")
            md = self.store.read_account_file(aid, "style_overrides.md")
            if md.startswith("（账号 "):
                md = f"# {aid} 风格与规则覆写（软品味层）\n\n"
            for slot, text in updates.items():
                if slot not in STYLE_SLOTS:
                    raise ValueError(f"未知覆写槽位 {slot!r}，允许: {list(STYLE_SLOTS)}")
                md = _replace_section(md, slot, str(text))
            self.store.write_account_file(aid, "style_overrides.md", md)
            self._append_changelog(aid, snap_id, "style_overrides.md", "update_slots", reason, verify_metric)
            return {"account_id": aid, "target": "style_overrides.md", "snapshot_id": snap_id, "updated_slots": list(updates.keys())}

        if target in ("manual", "sources"):
            filename = f"{target}.md"
            if not isinstance(updates, str) or not updates.strip():
                raise ValueError(f"{filename} 的 updates 必须是非空 Markdown 文本")
            snap_id = self._snapshot(aid, filename)
            self.store.write_account_file(aid, filename, updates.strip() + "\n")
            self._append_changelog(aid, snap_id, filename, "replace_doc", reason, verify_metric)
            return {"account_id": aid, "target": filename, "snapshot_id": snap_id}

        raise ValueError(f"不支持的 target: {target!r}（允许 profile_params / style_overrides / manual / sources）")

    def learn_from_edit(self, account_id, ai_draft, user_final, target="copy", apply=False, candidate_rules=None):
        """Compare AI draft vs user-edited final text, extract concrete diffs, optionally store (max 3)."""
        aid = validate_account_id(account_id)
        if not self.store.account_exists(aid):
            raise ValueError(f"账号不存在: {aid}")
        draft = str(ai_draft or "").strip()
        final = str(user_final or "").strip()
        if not draft or not final:
            raise ValueError("ai_draft 与 user_final 均不能为空")

        len_delta = len(final) - len(draft)
        diff_lines = list(
            difflib.unified_diff(
                draft.splitlines(),
                final.splitlines(),
                fromfile="ai_draft",
                tofile="user_final",
                lineterm="",
                n=1,
            )
        )
        # Detect common signal patterns
        observations = []
        if abs(len_delta) >= 20:
            direction = "精简" if len_delta < 0 else "扩充"
            observations.append(f"篇幅{direction} {abs(len_delta)} 字（{len(draft)} → {len(final)}）")
        if "#" in draft and "#" not in final:
            observations.append("删掉了全部 #标签（建议左移 profile.md: tietu.require_hashtags=false）")
        for cliché in ("值得注意的是", "总而言之", "不难发现", "首先", "其次", "最后"):
            if cliché in draft and cliché not in final:
                observations.append(f"删掉了AI常见套话「{cliché}」")
        if draft.count("！") > final.count("！"):
            observations.append("减少了感叹号，语气更克制")

        rules = [str(r).strip() for r in (candidate_rules or []) if str(r).strip()]
        if not rules:
            rules = observations[:]

        result = {
            "account_id": aid,
            "target": target,
            "length_delta": len_delta,
            "observations": observations,
            "candidate_rules": rules,
            "diff_preview": "\n".join(diff_lines[:40]),
            "applied": False,
        }
        if not apply:
            return result

        snap_id = self._snapshot(aid, "style_overrides.md")
        md = self.store.read_account_file(aid, "style_overrides.md")
        if md.startswith("（账号 "):
            md = f"# {aid} 风格与规则覆写（软品味层）\n\n"
        sec = _extract_section(md, "正反对比范例（最多3组）")
        examples = _parse_examples(sec)
        snippet_before = draft[:200] + ("…" if len(draft) > 200 else "")
        snippet_after = final[:200] + ("…" if len(final) > 200 else "")
        rule_line = "；".join(rules) if rules else "按修改前后对比校准语气"
        new_ex = (
            f"- **维度**：`{target}`（{now_str()}）\n"
            f"- **提炼偏好**：{rule_line}\n"
            f"- **改前**：{snippet_before.replace(chr(10), ' ')}\n"
            f"- **改后**：{snippet_after.replace(chr(10), ' ')}"
        )
        examples.append(new_ex)
        examples = examples[-MAX_EXAMPLES:]
        md = _replace_section(md, "正反对比范例（最多3组）", _format_examples(examples))
        self.store.write_account_file(aid, "style_overrides.md", md)
        self._append_changelog(aid, snap_id, "style_overrides.md", "learn_from_edit", rule_line[:120], f"target={target}")
        result["applied"] = True
        result["snapshot_id"] = snap_id
        result["kept_examples"] = len(examples)
        return result

    def list_history(self, account_id, filename=None):
        aid = validate_account_id(account_id)
        hdir = os.path.join(self.store.account_dir(aid), ".history")
        if not os.path.isdir(hdir):
            return []
        snaps = []
        for fn in sorted(os.listdir(hdir), reverse=True):
            if filename and not fn.endswith(f"_{filename}"):
                continue
            full = os.path.join(hdir, fn)
            if os.path.isfile(full):
                snaps.append({"snapshot_id": fn, "bytes": os.path.getsize(full)})
        return snaps

    def rollback(self, account_id, snapshot_id=None):
        aid = validate_account_id(account_id)
        hdir = os.path.join(self.store.account_dir(aid), ".history")
        if not os.path.isdir(hdir):
            raise ValueError(f"账号 {aid} 暂无历史快照可回滚")
        snaps = sorted([f for f in os.listdir(hdir) if os.path.isfile(os.path.join(hdir, f))], reverse=True)
        if not snaps:
            raise ValueError(f"账号 {aid} 暂无历史快照可回滚")
        chosen = (snapshot_id or "").strip() or snaps[0]
        if chosen not in snaps:
            raise ValueError(f"找不到快照 {chosen!r}，可用: {snaps[:5]}")
        # Filename is everything after the first 3 underscore parts (YYYYMMDD_HHMMSS_xxxx_filename)
        parts = chosen.split("_", 3)
        if len(parts) < 4:
            raise ValueError(f"非法快照文件名格式: {chosen}")
        orig_filename = parts[3]
        if orig_filename not in ("profile.md", "style_overrides.md", "manual.md", "sources.md"):
            raise ValueError(f"不支持回滚该文件: {orig_filename}")

        snap_path = os.path.join(hdir, chosen)
        target_path = os.path.join(self.store.account_dir(aid), orig_filename)
        backup_before = self._snapshot(aid, orig_filename)
        shutil.copy2(snap_path, target_path)
        self._append_changelog(aid, backup_before, orig_filename, "rollback", f"restored={chosen}", "")
        return {"account_id": aid, "restored_file": orig_filename, "from_snapshot": chosen, "backup_snapshot": backup_before}

    def audit_rules(self, account_id):
        aid = validate_account_id(account_id)
        if not self.store.account_exists(aid):
            raise ValueError(f"账号不存在: {aid}")
        md = self.store.read_account_file(aid, "style_overrides.md")
        raw_bytes = len(md.encode("utf-8"))
        bullets = [ln.strip() for ln in md.splitlines() if ln.strip().startswith("- ")]
        seen = {}
        dups = []
        for b in bullets:
            seen[b] = seen.get(b, 0) + 1
            if seen[b] == 2:
                dups.append(b)
        sec_ex = _extract_section(md, "正反对比范例（最多3组）")
        ex_count = len(_parse_examples(sec_ex))
        warnings = []
        if raw_bytes > MAX_STYLE_BYTES:
            warnings.append(f"style_overrides.md 体积偏大（{raw_bytes} 字节 > {MAX_STYLE_BYTES}），建议合并重复规则或删掉已失效条款")
        if len(bullets) > MAX_STYLE_BULLETS:
            warnings.append(f"style_overrides.md 规则条目过多（{len(bullets)} > {MAX_STYLE_BULLETS}），可能稀释模型注意力")
        if dups:
            warnings.append(f"发现 {len(dups)} 条重复规则，建议去重")
        if ex_count > MAX_EXAMPLES:
            warnings.append(f"正反对比范例超过上限（{ex_count} > {MAX_EXAMPLES}），建议保留最新 3 组")
        return {
            "account_id": aid,
            "bytes": raw_bytes,
            "bullet_count": len(bullets),
            "example_count": ex_count,
            "duplicate_count": len(dups),
            "healthy": len(warnings) == 0,
            "warnings": warnings,
        }
