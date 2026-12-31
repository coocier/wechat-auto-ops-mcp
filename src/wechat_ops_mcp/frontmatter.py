"""Minimal YAML frontmatter parser and deterministic serializer (stdlib only)."""
import re


def _strip_comment(line):
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    return line.rstrip()


def _parse_scalar(raw):
    val = raw.strip()
    if not val:
        return ""
    if (val.startswith('"') and val.endswith('"')) or (
        val.startswith("'") and val.endswith("'")
    ):
        inner = val[1:-1]
        if val.startswith('"'):
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        else:
            inner = inner.replace("''", "'")
        return inner
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        items = []
        buf = []
        in_single = False
        in_double = False
        for ch in inner:
            if ch == "'" and not in_double:
                in_single = not in_single
                buf.append(ch)
            elif ch == '"' and not in_single:
                in_double = not in_double
                buf.append(ch)
            elif ch == "," and not in_single and not in_double:
                item = "".join(buf).strip()
                if item:
                    items.append(_parse_scalar(item))
                buf = []
            else:
                buf.append(ch)
        tail = "".join(buf).strip()
        if tail:
            items.append(_parse_scalar(tail))
        return items
    if val == "{}":
        return {}
    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "none", "~"):
        return None
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    return val


def _split_kv(content):
    in_single = False
    in_double = False
    for idx, ch in enumerate(content):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(content) or content[idx + 1].isspace():
                return content[:idx].strip(), content[idx + 1 :].strip()
    raise ValueError(f"无法解析 frontmatter 行: {content!r}")


def parse_frontmatter(text):
    """Parse minimal YAML frontmatter (nested maps, lists, scalars) without PyYAML."""
    if not text:
        return {}, ""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise ValueError("profile.md YAML frontmatter 缺少结束分隔符 ---")

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :]).lstrip("\r\n")

    tokens = []
    for raw_line in fm_lines:
        cleaned = _strip_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        if "\t" in cleaned[:indent]:
            raise ValueError(f"frontmatter 缩进不允许使用 Tab: {raw_line!r}")
        tokens.append((indent, cleaned.lstrip(" ")))

    def parse_block(idx, min_indent):
        if idx >= len(tokens):
            return {}, idx
        if tokens[idx][1].startswith("- ") or tokens[idx][1] == "-":
            result = []
            list_indent = tokens[idx][0]
            while idx < len(tokens):
                ind, content = tokens[idx]
                if ind < min_indent or ind != list_indent:
                    break
                if not (content.startswith("- ") or content == "-"):
                    break
                item_raw = content[1:].strip()
                if not item_raw:
                    if idx + 1 < len(tokens) and tokens[idx + 1][0] > ind:
                        sub, idx = parse_block(idx + 1, tokens[idx + 1][0])
                        result.append(sub)
                    else:
                        result.append("")
                        idx += 1
                else:
                    result.append(_parse_scalar(item_raw))
                    idx += 1
            return result, idx

        result = {}
        map_indent = tokens[idx][0]
        while idx < len(tokens):
            ind, content = tokens[idx]
            if ind < min_indent or ind != map_indent:
                break
            if content.startswith("- ") or content == "-":
                break
            key, val_raw = _split_kv(content)
            if not key:
                raise ValueError(f"frontmatter key 不能为空: {content!r}")
            if val_raw:
                result[key] = _parse_scalar(val_raw)
                idx += 1
            else:
                if idx + 1 < len(tokens) and tokens[idx + 1][0] > ind:
                    sub, idx = parse_block(idx + 1, tokens[idx + 1][0])
                    result[key] = sub
                else:
                    result[key] = {}
                    idx += 1
        return result, idx

    meta, next_idx = parse_block(0, 0)
    if next_idx != len(tokens):
        raise ValueError(f"frontmatter 存在无法解析的缩进行: {tokens[next_idx][1]!r}")
    if not isinstance(meta, dict):
        raise ValueError("frontmatter 顶层必须是键值映射")
    return meta, body


def _needs_quote(s):
    if not s:
        return True
    if s.lower() in ("true", "false", "null", "none", "~"):
        return True
    if re.fullmatch(r"-?\d+", s):
        return True
    if s[0] in (" ", "[", "{", "-", ":", "#", "'", '"') or s[-1] == " ":
        return True
    return any(ch in s for ch in (": ", " #", "\n", "\r", ",", "[", "]"))


def format_scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, int):
        return str(value)
    s = str(value).replace("\n", " ").replace("\r", " ").strip()
    if _needs_quote(s):
        escaped = s.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return s


def dump_frontmatter(meta, body=""):
    """Serialize a dict of nested maps/lists/scalars back into valid YAML frontmatter."""
    lines = ["---"]

    def emit(obj, indent):
        pad = " " * indent
        for key, val in obj.items():
            if isinstance(val, dict):
                if not val:
                    lines.append(f"{pad}{key}: {{}}")
                else:
                    lines.append(f"{pad}{key}:")
                    emit(val, indent + 2)
            elif isinstance(val, list):
                items = ", ".join(format_scalar(v) for v in val)
                lines.append(f"{pad}{key}: [{items}]")
            else:
                lines.append(f"{pad}{key}: {format_scalar(val)}")

    emit(meta, 0)
    lines.append("---")
    if body:
        lines.append("")
        lines.append(body.rstrip())
    return "\n".join(lines) + "\n"
