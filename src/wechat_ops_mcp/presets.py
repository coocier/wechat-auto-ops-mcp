"""Built-in domain preset loader and markdown renderer (stdlib only)."""
import json
import os

from .paths import BUILTIN_PRESETS_DIR


def list_presets():
    if not os.path.isdir(BUILTIN_PRESETS_DIR):
        return []
    items = []
    for fn in sorted(os.listdir(BUILTIN_PRESETS_DIR)):
        if not fn.endswith(".json"):
            continue
        path = os.path.join(BUILTIN_PRESETS_DIR, fn)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        if isinstance(data, dict) and data.get("id"):
            items.append(data)
    return items


def get_preset(preset_id):
    pid = (preset_id or "general").strip().lower()
    path = os.path.join(BUILTIN_PRESETS_DIR, f"{pid}.json")
    if not os.path.isfile(path):
        available = [p.get("id") for p in list_presets()]
        raise ValueError(f"未知行业预设包 {preset_id!r}，可选: {', '.join(available)}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def render_sources_table(sources):
    lines = [
        "| 分类 | 信源名称 | 地址 / 入口 | 信号类型 | 新鲜度窗口 | 过滤与使用说明 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    if not sources:
        lines.append("| 核心源 | [待补充] | [URL 或渠道] | [痛点/速度/深度/实测] | 7 天 | [过滤噪音规则] |")
        return "\n".join(lines)
    for src in sources:
        if isinstance(src, str):
            s = src.strip()
            if s:
                lines.append(f"| 自定义源 | {s} | {s} | 用户指定 | 按需 | 按本号定位筛选 |")
            continue
        if not isinstance(src, dict):
            continue
        cat = str(src.get("category") or "核心源").replace("|", "/")
        name = str(src.get("name") or src.get("url") or "未命名").replace("|", "/")
        url = str(src.get("url") or "-").replace("|", "/")
        sig = str(src.get("signal") or "增量").replace("|", "/")
        fresh = str(src.get("freshness") or "7 天").replace("|", "/")
        note = str(src.get("note") or "-").replace("|", "/")
        lines.append(f"| {cat} | {name} | {url} | {sig} | {fresh} | {note} |")
    return "\n".join(lines)


def render_noise_filters(filters):
    if not filters:
        return "- 排除：纯通稿、软文促销、标题党、无可核实数字的泛泛观点、与本号定位无关的内容。"
    return "\n".join(f"- {str(item).strip()}" for item in filters if str(item).strip())
