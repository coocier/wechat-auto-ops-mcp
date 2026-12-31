"""Pluggable server-side image generation and TTL asset:// store (stdlib only).

Supported providers:
- openai_compat: POST {base_url}/images/generations (handles b64_json and url)
- gemini:        Google Gemini / Imagen official REST API
                 - model starting with `imagen-` -> :predict
                 - other image models (e.g. gemini-2.5-flash-image) -> :generateContent
"""
import base64
import json
import os
import re
import secrets
import time
import urllib.request

ASSET_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")
DEFAULT_ASSET_TTL_SECONDS = 24 * 3600
MAX_IMAGE_BYTES = 10 * 1024 * 1024


def detect_image_type(raw, allow_webp=False):
    if raw[:3] == b"\xff\xd8\xff":
        return ".jpg", "image/jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png", "image/png"
    if allow_webp and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp", "image/webp"
    return None, None


def _sanitize(text, secrets_list):
    out = str(text)
    for sec in secrets_list:
        if sec:
            out = out.replace(sec, "***")
    return out


def _download_url(url, max_bytes=MAX_IMAGE_BYTES, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent": "wechat-auto-ops-mcp/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"下载图片超过上限 {max_bytes // 1024}KB")
    return raw


class AssetStore:
    """Stores temporary image bytes under <tmp_assets_dir> addressed by asset://<id>."""

    def __init__(self, assets_dir, ttl_seconds=DEFAULT_ASSET_TTL_SECONDS):
        self.assets_dir = os.path.abspath(os.path.expanduser(assets_dir))
        self.ttl_seconds = ttl_seconds

    def _safe_base(self, asset_id):
        if not isinstance(asset_id, str) or not ASSET_ID_RE.match(asset_id):
            raise ValueError(f"非法 asset ID: {asset_id!r}")
        base = os.path.realpath(self.assets_dir)
        target = os.path.realpath(os.path.join(self.assets_dir, asset_id))
        if not target.startswith(base + os.sep):
            raise ValueError("非法 asset 路径")
        return target

    def prune_expired(self, now=None):
        if not os.path.isdir(self.assets_dir):
            return 0
        ts = now if now is not None else time.time()
        removed = 0
        for fn in os.listdir(self.assets_dir):
            if not fn.endswith(".json"):
                continue
            meta_path = os.path.join(self.assets_dir, fn)
            try:
                with open(meta_path, encoding="utf-8") as f:
                    meta = json.load(f)
                created = float(meta.get("created_at", 0))
            except Exception:
                continue
            if ts - created > self.ttl_seconds:
                aid = fn[:-5]
                ext = meta.get("ext", "")
                for p in (meta_path, os.path.join(self.assets_dir, aid + ext)):
                    if os.path.isfile(p):
                        try:
                            os.remove(p)
                            removed += 1
                        except OSError:
                            pass
        return removed

    def put(self, raw, ext, mime, metadata=None, asset_id=None):
        os.makedirs(self.assets_dir, exist_ok=True)
        self.prune_expired()
        aid = asset_id or ("img_" + secrets.token_hex(8))
        base = self._safe_base(aid)
        data_path = base + ext
        meta_path = base + ".json"
        with open(data_path, "wb") as f:
            f.write(raw)
        meta = {
            "asset_id": aid,
            "ext": ext,
            "mime": mime,
            "bytes": len(raw),
            "created_at": time.time(),
        }
        if isinstance(metadata, dict):
            meta.update(metadata)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
        return f"asset://{aid}", meta

    def get(self, asset_ref, max_bytes=MAX_IMAGE_BYTES):
        aid = asset_ref[len("asset://") :].strip() if asset_ref.startswith("asset://") else asset_ref.strip()
        base = self._safe_base(aid)
        meta_path = base + ".json"
        if not os.path.isfile(meta_path):
            raise ValueError(f"找不到图片句柄 {asset_ref}（可能已过期清理，默认 TTL 24 小时，请重新生成）")
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        created = float(meta.get("created_at", 0))
        if time.time() - created > self.ttl_seconds:
            raise ValueError(f"图片句柄 {asset_ref} 已过期，请重新生成")
        data_path = base + str(meta.get("ext", ".png"))
        if not os.path.isfile(data_path):
            raise ValueError(f"图片句柄 {asset_ref} 对应的文件缺失")
        with open(data_path, "rb") as f:
            raw = f.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ValueError(f"图片句柄 {asset_ref} 超过大小上限 {max_bytes // 1024}KB")
        ext, mime = detect_image_type(raw, allow_webp=False)
        if not ext:
            raise ValueError(f"图片句柄 {asset_ref} 格式不支持，仅允许 jpg/png")
        return raw, ext, mime


def _size_to_aspect_ratio(size):
    s = (size or "1024x1536").lower().strip()
    if s in ("3:4", "9:16", "1:1", "4:3", "16:9"):
        return s
    if "x" in s:
        try:
            w, h = [int(p) for p in s.split("x", 1)]
            if h > w * 1.4:
                return "9:16"
            if h > w * 1.1:
                return "3:4"
            if w > h * 1.4:
                return "16:9"
            if w > h * 1.1:
                return "4:3"
            return "1:1"
        except ValueError:
            pass
    return "3:4"


class ImageGenerator:
    """Server-side image generation returning short asset://<id> handles."""

    def __init__(self, paths, asset_store=None, timeout=90):
        self.paths = paths
        self.asset_store = asset_store or AssetStore(paths.tmp_assets_dir)
        self.timeout = timeout

    def _resolve_provider(self, provider_name=None):
        cfg = self.paths.load_global_config().get("image_gen", {})
        if not cfg.get("enabled"):
            raise RuntimeError(
                "服务端 generate_image 尚未启用。请在 WECHAT_OPS_HOME/config.json 配置 image_gen.enabled=true，"
                "并在 secrets/mcp_accounts.json 的 image_providers 中填入对应 API Key（绝勿在聊天框发送 Key）。"
            )
        providers = cfg.get("providers") or {}
        chosen = (provider_name or cfg.get("default_provider") or "").strip()
        if not chosen or chosen not in providers:
            available = ", ".join(sorted(providers.keys())) or "无"
            raise ValueError(f"未知生图 provider {chosen!r}，当前已配置: {available}")
        p_cfg = dict(providers[chosen])
        p_type = str(p_cfg.get("type") or "").strip().lower()
        if p_type not in ("openai_compat", "gemini"):
            raise ValueError(f"不支持的生图适配器类型 {p_type!r}（仅支持 openai_compat / gemini）")
        secrets_data = self.paths.load_secrets()
        p_sec = (secrets_data.get("image_providers") or {}).get(chosen) or {}
        api_key = str(p_sec.get("api_key") or "").strip()
        if not api_key:
            raise RuntimeError(f"凭证文件缺少 image_providers.{chosen}.api_key")
        p_cfg["api_key"] = api_key
        p_cfg["name"] = chosen
        return p_cfg

    def _call_openai_compat(self, p_cfg, prompt, size):
        base_url = str(p_cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/")
        model = str(p_cfg.get("model") or "gpt-image-1").strip()
        url = f"{base_url}/images/generations"
        payload = {"model": model, "prompt": prompt, "n": 1, "size": size or "1024x1536"}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {p_cfg['api_key']}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as exc:
            raise RuntimeError(f"openai_compat 生图失败: {_sanitize(exc, [p_cfg['api_key']])}")
        items = data.get("data") or []
        if not items or not isinstance(items[0], dict):
            raise RuntimeError("openai_compat 生图响应缺少 data[0]")
        first = items[0]
        if first.get("b64_json"):
            return base64.b64decode(first["b64_json"]), model
        if first.get("url"):
            return _download_url(first["url"], timeout=self.timeout), model
        raise RuntimeError("openai_compat 生图响应既无 b64_json 也无 url")

    def _call_gemini(self, p_cfg, prompt, size):
        base_url = str(p_cfg.get("base_url") or "https://generativelanguage.googleapis.com").rstrip("/")
        model = str(p_cfg.get("model") or "gemini-2.5-flash-image").strip()
        api_key = p_cfg["api_key"]
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}

        if model.lower().startswith("imagen-"):
            url = f"{base_url}/v1beta/models/{model}:predict"
            payload = {
                "instances": [{"prompt": prompt}],
                "parameters": {
                    "sampleCount": 1,
                    "aspectRatio": _size_to_aspect_ratio(size),
                },
            }
            req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
            except Exception as exc:
                raise RuntimeError(f"gemini imagen 生图失败: {_sanitize(exc, [api_key])}")
            preds = data.get("predictions") or []
            if not preds or not preds[0].get("bytesBase64Encoded"):
                raise RuntimeError("gemini imagen 响应缺少 predictions[0].bytesBase64Encoded")
            return base64.b64decode(preds[0]["bytesBase64Encoded"]), model

        url = f"{base_url}/v1beta/models/{model}:generateContent"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as exc:
            raise RuntimeError(f"gemini generateContent 生图失败: {_sanitize(exc, [api_key])}")
        candidates = data.get("candidates") or []
        for cand in candidates:
            parts = ((cand.get("content") or {}).get("parts")) or []
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data")
                if isinstance(inline, dict) and inline.get("data"):
                    return base64.b64decode(inline["data"]), model
        raise RuntimeError("gemini 响应中未找到 inlineData 图片")

    def generate(self, prompt, size="1024x1536", provider=None):
        text = (prompt or "").strip()
        if not text:
            raise ValueError("生图 prompt 不能为空")
        p_cfg = self._resolve_provider(provider)
        if p_cfg["type"] == "openai_compat":
            raw, model = self._call_openai_compat(p_cfg, text, size)
        else:
            raw, model = self._call_gemini(p_cfg, text, size)
        ext, mime = detect_image_type(raw, allow_webp=False)
        if not ext:
            raise RuntimeError("生图服务返回了非 jpg/png 数据，请检查模型输出格式")
        asset_ref, meta = self.asset_store.put(
            raw,
            ext,
            mime,
            metadata={"provider": p_cfg["name"], "model": model, "size": size},
        )
        return {
            "asset_ref": asset_ref,
            "mime": mime,
            "bytes": meta["bytes"],
            "provider": p_cfg["name"],
            "model": model,
            "ttl_hours": round(self.asset_store.ttl_seconds / 3600, 1),
        }
