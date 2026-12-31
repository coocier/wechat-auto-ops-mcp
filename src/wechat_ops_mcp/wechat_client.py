"""Multi-account WeChat client with unified ImageRef, L0/L1 Outbox & 40164 IP parser."""
import base64
import json
import os
import re
import shlex
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid

from .image_gen import AssetStore, detect_image_type
from .outbox import OutboxStore
from .paths import WorkspacePaths, now_str

DEFAULT_WX_API_BASE = "https://api.weixin.qq.com"
TOKEN_MARGIN_SECONDS = 300
MAX_COVER_BYTES = 10 * 1024 * 1024
MAX_INLINE_BYTES = 1 * 1024 * 1024
MAX_TIETU_IMAGE_BYTES = 10 * 1024 * 1024

IP_40164_RE = re.compile(r"invalid\s+ip\s+([0-9a-fA-F.:]+)", re.IGNORECASE)
GDRIVE_PATTERNS = (
    re.compile(r"^gdrive://([a-zA-Z0-9_-]{10,})$"),
    re.compile(r"^https?://drive\.google\.com/file/d/([a-zA-Z0-9_-]{10,})"),
    re.compile(r"^https?://drive\.google\.com/open\?[^#]*\bid=([a-zA-Z0-9_-]{10,})"),
    re.compile(r"^https?://drive\.google\.com/uc\?[^#]*\bid=([a-zA-Z0-9_-]{10,})"),
)


def normalize_gdrive_url(value):
    """Return (download_url, is_gdrive). Converts share links and gdrive://<id>."""
    val = (value or "").strip()
    for pat in GDRIVE_PATTERNS:
        m = pat.match(val)
        if m:
            fid = m.group(1)
            return f"https://drive.google.com/uc?export=download&id={fid}", True
    return val, False


def extract_40164_ip(text):
    m = IP_40164_RE.search(str(text or ""))
    return m.group(1) if m else ""


def _download_img(url, label, max_bytes):
    req = urllib.request.Request(url, headers={"User-Agent": "wechat-auto-ops-mcp/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read(max_bytes + 1)
    except Exception as exc:
        raise RuntimeError(f"{label} 下载失败（{url}）：{exc}")


def resolve_image_ref(value, label, max_bytes, asset_store=None, allow_local_files=False, allow_webp=False):
    """Resolve unified ImageRef: asset:// | https:// | file:// (stdio only) | base64."""
    val = (value or "").strip() if isinstance(value, str) else ""
    if not val:
        raise ValueError(f"{label} 为空")

    if val.startswith("asset://"):
        if asset_store is None:
            raise ValueError(f"{label} 传入了 asset:// 句柄，但服务端未挂载 AssetStore")
        return asset_store.get(val, max_bytes=max_bytes)

    norm_url, is_gdrive = normalize_gdrive_url(val)
    if is_gdrive or norm_url.startswith(("http://", "https://")):
        raw = _download_img(norm_url, label, max_bytes)
        if is_gdrive:
            head = raw.lstrip()[:24].lower()
            if head.startswith((b"<!doctype", b"<html", b"<")):
                raise ValueError(
                    f"{label} Google Drive 返回了网页而非图片数据："
                    "请确认该文件已开启「知道链接的任何人可查看」，或直接提供可公开下载的图床直链。"
                )
    elif val.startswith("file://") or (os.path.isabs(val) and os.path.exists(val)):
        if not allow_local_files:
            raise ValueError(
                f"安全拦截：{label} 在远程 HTTP 模式下禁止读取本地文件路径（{val[:40]}...）。"
                "请改用服务端 generate_image 返回的 asset:// 短句柄，或传入公网 https:// 图片直链；"
                "如需直读本机磁盘文件，请使用本地 `--stdio` 模式。"
            )
        local_path = val[len("file://") :] if val.startswith("file://") else val
        local_path = urllib.parse.unquote(local_path)
        if not os.path.isfile(local_path):
            raise ValueError(f"{label} 本地文件不存在：{local_path}")
        raw = open(local_path, "rb").read(max_bytes + 1)
    else:
        try:
            raw = base64.b64decode(val, validate=True)
        except Exception:
            raise ValueError(
                f"{label} 不是合法 Base64 或图片引用。"
                "提示：若在纯云端沙盒（如 Gemini/ChatGPT/Claude 网页端）调用，"
                "大图转 Base64 极易被上下文截断。"
                "请改用 `generate_image` 获取 `asset://` 短句柄，或传入 `https://` 图片直链。"
            )

    if not raw:
        raise ValueError(f"{label} 为空")
    if len(raw) > max_bytes:
        raise ValueError(f"{label} 超过上限 {max_bytes // 1024}KB（当前 {len(raw) // 1024}KB）")
    ext, mime = detect_image_type(raw, allow_webp=allow_webp)
    if not ext:
        allowed = "jpg/png/webp" if allow_webp else "jpg/png"
        raise ValueError(f"{label} 格式不支持，只接受 {allowed}")
    return raw, ext, mime


def _sanitize_error_text(text, secrets_to_hide):
    out = str(text)
    for sec in secrets_to_hide:
        if sec:
            out = out.replace(sec, "***")
    return out


class WeChatIPWhitelistError(RuntimeError):
    def __init__(self, message, detected_ip=""):
        super().__init__(message)
        self.detected_ip = detected_ip


def _is_placeholder_secret(val):
    s = str(val or "").strip().lower()
    if not s:
        return True
    return any(m in s for m in ("replace_with_", "your_", "wx_example", "wx000000"))


class WeChatClient:
    def __init__(
        self,
        paths=None,
        asset_store=None,
        outbox_store=None,
        timeout=60,
        ssh_runner=None,
        force_direct=False,
    ):
        self.paths = paths or WorkspacePaths()
        self.asset_store = asset_store or AssetStore(self.paths.tmp_assets_dir)
        self.outbox_store = outbox_store or OutboxStore(self.paths.outbox_dir)
        self.timeout = timeout
        self.ssh_runner = ssh_runner
        self.force_direct = bool(force_direct)
        self._lock = threading.Lock()
        self._token_cache = {}  # account_id -> (token, expires_at)

    def _infra_tier(self):
        if self.force_direct:
            return "L3_cloud_direct"
        return os.environ.get("WECHAT_INFRA_TIER") or self.paths.load_global_config().get(
            "infra_tier", "L1_local_direct"
        )

    def _ssh_bridge_call(self, req_payload):
        sb = self.paths.load_global_config().get("ssh_bridge") or {}
        host = str(sb.get("host") or os.environ.get("WECHAT_SSH_HOST") or "").strip()
        if not host:
            raise RuntimeError("L3_ssh_bridge 尚未配置 ssh_bridge.host（自有固定 IP 云服务器地址）")
        user = str(sb.get("user") or os.environ.get("WECHAT_SSH_USER") or "").strip()
        port = int(sb.get("port") or os.environ.get("WECHAT_SSH_PORT") or 22)
        key_path = os.path.expanduser(str(sb.get("key_path") or os.environ.get("WECHAT_SSH_KEY") or "").strip())
        remote_cmd = str(sb.get("remote_cmd") or "wechat-ops remote-push").strip()
        remote_home = str(sb.get("remote_home") or "").strip()
        if remote_home:
            remote_cmd = f"WECHAT_OPS_HOME={shlex.quote(remote_home)} {remote_cmd}"

        target = f"{user}@{host}" if user else host
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-p", str(port)]
        if key_path:
            cmd.extend(["-i", key_path])
        cmd.extend([target, remote_cmd])

        stdin_text = json.dumps(req_payload, ensure_ascii=False)
        if self.ssh_runner is not None:
            out_text = self.ssh_runner(cmd, stdin_text)
        else:
            proc = subprocess.run(cmd, input=stdin_text, text=True, capture_output=True, timeout=self.timeout + 30)
            if proc.returncode != 0:
                raise RuntimeError(f"SSH 桥接执行失败（exit={proc.returncode}）：{(proc.stderr or proc.stdout).strip()}")
            out_text = proc.stdout

        raw_out = (out_text or "").strip()
        if not raw_out:
            raise RuntimeError("SSH 桥接远端无返回输出")
        try:
            resp = json.loads(raw_out.splitlines()[-1])
        except Exception:
            raise RuntimeError(f"SSH 桥接返回非 JSON 内容：{raw_out[:200]}")
        if not resp.get("ok"):
            err_msg = str(resp.get("error") or "远端执行失败")
            if resp.get("errcode") == 40164 or "40164" in err_msg:
                raise WeChatIPWhitelistError(err_msg, detected_ip=resp.get("detected_ip") or extract_40164_ip(err_msg))
            raise RuntimeError(err_msg)
        return resp.get("message", "")

    def _normalize_creds(self, raw):
        if not isinstance(raw, dict):
            raise RuntimeError("公众号凭证格式错误，应为 JSON 对象")
        appid = str(raw.get("appid") or "").strip()
        secret = str(raw.get("secret") or "").strip()
        if not appid or not secret:
            raise RuntimeError("公众号凭证缺少 appid 或 secret")
        if _is_placeholder_secret(appid) or _is_placeholder_secret(secret):
            raise RuntimeError(
                "检测到尚未替换的模板占位凭证（如 wx_REPLACE_WITH_YOUR_APPID）。"
                "请运行 `wechat-ops set-secret --account <account_id>` 或直接编辑 `0600` 权限的 `secrets/mcp_accounts.json`。"
            )
        gcfg = self.paths.load_global_config()
        default_api_base = os.environ.get("WECHAT_API_BASE") or gcfg.get("wechat_api_base") or DEFAULT_WX_API_BASE
        default_proxy = os.environ.get("WECHAT_PROXY_URL") if "WECHAT_PROXY_URL" in os.environ else gcfg.get("wechat_proxy_url", "")
        default_relay = os.environ.get("WECHAT_RELAY_TOKEN", "")
        api_base = str(raw.get("api_base") or default_api_base).strip().rstrip("/") or DEFAULT_WX_API_BASE
        proxy_url = str(raw.get("proxy_url") if "proxy_url" in raw else default_proxy).strip()
        relay_token = str(raw.get("relay_token") if "relay_token" in raw else default_relay).strip()
        return {
            "appid": appid,
            "secret": secret,
            "api_base": api_base,
            "proxy_url": proxy_url,
            "relay_token": relay_token,
        }

    def load_account_credentials(self, account_id):
        data = self.paths.load_secrets()
        accounts_map = data.get("accounts") or {}
        if account_id not in accounts_map:
            raise RuntimeError(
                f"凭证文件 {os.path.basename(self.paths.secrets_file)} 中未找到账号 {account_id}。"
                "请运行 `wechat-ops set-secret --account "
                f"{account_id}` 或访问带授权口令的 `/setup/secrets` 录入（切勿在聊天框发送 AppSecret）。"
            )
        return self._normalize_creds(accounts_map[account_id])

    def has_credentials(self, account_id):
        if self._infra_tier() == "L3_ssh_bridge":
            sb = self.paths.load_global_config().get("ssh_bridge") or {}
            return bool(str(sb.get("host") or os.environ.get("WECHAT_SSH_HOST") or "").strip())
        try:
            self.load_account_credentials(account_id)
            return True
        except Exception:
            return False

    def _build_opener(self, proxy_url):
        if proxy_url:
            handler = urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
            return urllib.request.build_opener(handler)
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _wx_call(self, creds, path, query=None, json_body=None, multipart=None):
        qs = urllib.parse.urlencode(query or {})
        url = f"{creds['api_base']}{path}"
        if qs:
            url = f"{url}?{qs}"
        headers = {}
        if creds.get("relay_token"):
            headers["X-Relay-Token"] = creds["relay_token"]

        data = None
        method = "GET"
        if multipart is not None:
            raw, ext, mime, field = multipart
            boundary = uuid.uuid4().hex
            data = (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{field}"; filename="img{ext}"\r\n'
                f"Content-Type: {mime}\r\n\r\n"
            ).encode("utf-8") + raw + f"\r\n--{boundary}--\r\n".encode("utf-8")
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
            method = "POST"
        elif json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
            method = "POST"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        opener = self._build_opener(creds.get("proxy_url", ""))
        sensitive = [creds.get("secret", ""), creds.get("relay_token", "")]
        if query and query.get("access_token"):
            sensitive.append(query["access_token"])
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                raw_resp = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw_resp)
        except Exception as exc:
            raise RuntimeError(f"微信接口调用失败（{path}）：{_sanitize_error_text(exc, sensitive)}")

    def _get_token(self, account_id, creds, force_refresh=False):
        now = time.time()
        with self._lock:
            cached = self._token_cache.get(account_id)
            if not force_refresh and cached and cached[1] > now:
                return cached[0]
        data = self._wx_call(
            creds,
            "/cgi-bin/token",
            query={"grant_type": "client_credential", "appid": creds["appid"], "secret": creds["secret"]},
        )
        token = data.get("access_token")
        if not token:
            errcode = data.get("errcode")
            errmsg = str(data.get("errmsg") or "")
            if errcode == 40164:
                ip = extract_40164_ip(errmsg)
                raise WeChatIPWhitelistError(
                    f"[{account_id}] 微信 IP 白名单拦截（errcode=40164）：当前出口 IP {ip or '未知'} 不在白名单中。",
                    detected_ip=ip,
                )
            raise RuntimeError(f"[{account_id}] 取 token 失败 errcode={errcode} errmsg={errmsg}")
        expires_in = int(data.get("expires_in") or 7200)
        expires_at = now + max(expires_in - TOKEN_MARGIN_SECONDS, 60)
        with self._lock:
            self._token_cache[account_id] = (token, expires_at)
        return token

    def _call_with_token(self, account_id, creds, path, query=None, json_body=None, multipart=None):
        token = self._get_token(account_id, creds)
        q = dict(query or {})
        q["access_token"] = token
        data = self._wx_call(creds, path, query=q, json_body=json_body, multipart=multipart)
        if data.get("errcode") in (40001, 42001):
            token = self._get_token(account_id, creds, force_refresh=True)
            q["access_token"] = token
            data = self._wx_call(creds, path, query=q, json_body=json_body, multipart=multipart)
        if data.get("errcode") == 40164:
            ip = extract_40164_ip(data.get("errmsg", ""))
            raise WeChatIPWhitelistError(
                f"[{account_id}] 微信 IP 白名单拦截（errcode=40164）：当前出口 IP {ip or '未知'} 不在白名单中。",
                detected_ip=ip,
            )
        return data

    def upload_permanent_image(self, account_id, creds, raw, ext, mime):
        data = self._call_with_token(
            account_id,
            creds,
            "/cgi-bin/material/add_material",
            query={"type": "image"},
            multipart=(raw, ext, mime, "media"),
        )
        media_id = data.get("media_id")
        if not media_id:
            raise RuntimeError(f"[{account_id}] 永久图片素材上传失败 errcode={data.get('errcode')} errmsg={data.get('errmsg')}")
        return media_id

    def upload_inline_image(self, account_id, creds, raw, ext, mime):
        data = self._call_with_token(
            account_id,
            creds,
            "/cgi-bin/media/uploadimg",
            multipart=(raw, ext, mime, "media"),
        )
        url = data.get("url")
        if not url:
            raise RuntimeError(f"[{account_id}] 内嵌图片上传失败 errcode={data.get('errcode')} errmsg={data.get('errmsg')}")
        return url

    def check_account(self, account_id, account_name):
        if self._infra_tier() == "L3_ssh_bridge":
            return self._ssh_bridge_call(
                {"action": "check", "account_id": account_id, "account_name": account_name}
            )
        creds = self.load_account_credentials(account_id)
        data = self._call_with_token(account_id, creds, "/cgi-bin/draft/count")
        if "errcode" in data and data.get("errcode") not in (0, None):
            raise RuntimeError(f"[{account_id}] 草稿接口检查失败 errcode={data.get('errcode')} errmsg={data.get('errmsg')}")
        total = data.get("total_count", "未知")
        return f"ok：[{account_id} / {account_name}] 草稿接口可用（当前草稿总数：{total}）"

    def list_drafts(self, account_id, account_name, offset=0, count=20):
        off = max(int(offset or 0), 0)
        cnt = min(max(int(count or 20), 1), 20)
        if self._infra_tier() == "L3_ssh_bridge":
            return self._ssh_bridge_call(
                {
                    "action": "list_drafts",
                    "account_id": account_id,
                    "account_name": account_name,
                    "args": {"offset": off, "count": cnt},
                }
            )
        creds = self.load_account_credentials(account_id)
        data = self._call_with_token(
            account_id,
            creds,
            "/cgi-bin/draft/batchget",
            json_body={"offset": off, "count": cnt, "no_content": 1},
        )
        if "errcode" in data and data.get("errcode") not in (0, None):
            raise RuntimeError(f"[{account_id}] 获取草稿列表失败 errcode={data.get('errcode')} errmsg={data.get('errmsg')}")
        total = data.get("total_count", 0)
        items = data.get("item") or []
        lines = [f"账号【{account_name}】（{account_id}）草稿箱共 {total} 篇（本次返回 {len(items)} 篇，offset={off}）："]
        for idx, item in enumerate(items, off + 1):
            mid = item.get("media_id", "")
            ut = item.get("update_time")
            ts_str = now_str(ut) if ut else "未知时间"
            news_items = ((item.get("content") or {}).get("news_item")) or []
            title = (news_items[0].get("title") if news_items else "") or "（无标题）"
            art_type = (news_items[0].get("article_type") if news_items else "") or "news"
            lines.append(f"{idx}. [{art_type}] 《{title}》 | media_id={mid} | 更新于 {ts_str}")
        if not items:
            lines.append("（当前草稿箱为空）")
        return "\n".join(lines)

    def _send_tietu_direct(self, account_id, account_name, payload, decoded_images):
        creds = self.load_account_credentials(account_id)
        image_list = []
        for raw, ext, mime in decoded_images:
            mid = self.upload_permanent_image(account_id, creds, raw, ext, mime)
            image_list.append({"image_media_id": mid})
        article = {
            "article_type": "newspic",
            "title": payload["title"],
            "content": payload["content"],
            "need_open_comment": 1,
            "only_fans_can_comment": 0,
            "image_info": {"image_list": image_list},
        }
        if payload.get("author"):
            article["author"] = payload["author"]
        data = self._call_with_token(account_id, creds, "/cgi-bin/draft/add", json_body={"articles": [article]})
        media_id = data.get("media_id")
        if not media_id:
            raise RuntimeError(f"[{account_id}] 建贴图草稿失败 errcode={data.get('errcode')} errmsg={data.get('errmsg')}")
        return media_id

    def _send_article_direct(self, account_id, payload, cover_tuple, decoded_images):
        creds = self.load_account_credentials(account_id)
        content = payload["content_html"]
        thumb_media_id = self.upload_permanent_image(account_id, creds, *cover_tuple)
        for i, (raw, ext, mime) in enumerate(decoded_images, 1):
            img_url = self.upload_inline_image(account_id, creds, raw, ext, mime)
            content = content.replace("{{img%d}}" % i, img_url)
        if re.search(r"\{\{img\d+\}\}", content):
            raise RuntimeError("正文仍有未替换的占位符，草稿未建")
        article = {
            "article_type": "news",
            "title": payload["title"],
            "thumb_media_id": thumb_media_id,
            "content": content,
            "need_open_comment": 1,
            "only_fans_can_comment": 0,
        }
        for k in ("author", "digest", "content_source_url"):
            if payload.get(k):
                article[k] = payload[k]
        data = self._call_with_token(account_id, creds, "/cgi-bin/draft/add", json_body={"articles": [article]})
        media_id = data.get("media_id")
        if not media_id:
            raise RuntimeError(f"[{account_id}] 建长文草稿失败 errcode={data.get('errcode')} errmsg={data.get('errmsg')}")
        return media_id

    def _format_40164_msg(self, rec):
        ip_tip = f"`{rec['detected_ip']}`" if rec.get("detected_ip") else "当前公网出口 IP"
        return (
            f"稿件与图片已安全暂存至 Outbox（job_id={rec['job_id']}，目录={rec['bundle_dir']}），无需重新生成。\n"
            f"原因：微信返回 IP 白名单拦截（errcode=40164），检测到出口 IP：{ip_tip}。\n"
            f"操作步骤：\n"
            f"1. 登录微信公众平台「设置与开发 → 基本配置 → IP 白名单」，追加 {ip_tip}（建议保留旧 IP）；\n"
            f"2. 保存后运行 `wechat-ops flush --account {rec['account_id']}`（或在对话中调用 `retry_outbox`）即可一键补推，零 Token 重算。"
        )

    def push_tietu(self, account_id, meta, args, allow_local_files=False, export_only=False):
        account_name = meta.get("name", account_id)
        modes = meta.get("content_modes") or []
        if "tietu" not in modes:
            raise ValueError(f"账号【{account_name}】（{account_id}）未启用贴图（tietu）形态，当前允许：{modes}")
        cfg = meta.get("tietu") if isinstance(meta.get("tietu"), dict) else {}
        title_max = min(int(cfg.get("title_max_len", 20)), 32)
        content_min = int(cfg.get("content_min_len", 50))
        content_max = int(cfg.get("content_max_len", 600))
        min_paragraphs = int(cfg.get("min_paragraphs", 3))
        require_hashtags = bool(cfg.get("require_hashtags", True))
        max_images = min(int(cfg.get("max_images", 20)), 20)

        title = (args.get("title") or "").strip()
        author = (args.get("author") or "").strip()
        content = args.get("content") or ""
        if not title or len(title) > title_max:
            raise ValueError(f"标题须为 1-{title_max} 字，当前 {len(title)} 字")
        if len(author) > 16:
            raise ValueError(f"作者须 ≤16 字，当前 {len(author)} 字")
        if not (content_min <= len(content) <= content_max):
            raise ValueError(f"正文字数须在 {content_min}-{content_max} 字之间，当前 {len(content)} 字")
        paragraphs = [p for p in re.split(r"\n\s*\n", content.strip()) if p.strip()]
        if len(paragraphs) < min_paragraphs:
            raise ValueError(f"正文须至少 {min_paragraphs} 段（段间空一行），当前 {len(paragraphs)} 段")
        if require_hashtags and "#" not in content:
            raise ValueError("正文末尾须带话题标签（#标签）")

        has_single = "image_base64" in args and args.get("image_base64") not in (None, "")
        has_multi = "images" in args and args.get("images") is not None
        if has_single and has_multi:
            raise ValueError("image_base64 与 images 不能同时传入，请只传其中一个")
        if not has_single and not has_multi:
            raise ValueError("请提供 image_base64（单图）或 images（图片引用数组：asset:// / https:// / 本地路径）")

        raw_images = [args.get("image_base64")] if has_single else args.get("images")
        if not isinstance(raw_images, list) or not raw_images:
            raise ValueError("images 必须是非空数组")
        if len(raw_images) > max_images:
            raise ValueError(f"账号【{account_name}】贴图图片上限 {max_images} 张，当前 {len(raw_images)} 张")

        decoded = [
            resolve_image_ref(
                val,
                f"贴图第{i + 1}张",
                MAX_TIETU_IMAGE_BYTES,
                asset_store=self.asset_store,
                allow_local_files=allow_local_files,
                allow_webp=False,
            )
            for i, val in enumerate(raw_images)
        ]
        payload = {"title": title, "content": content, "author": author}

        if export_only or self._infra_tier() == "L0_local_export":
            rec = self.outbox_store.save_job(account_id, account_name, "tietu", "exported", payload, decoded)
            return (
                f"已导出本地成品包（L0 免 API 模式）：账号【{account_name}】（{account_id}） "
                f"标题《{title}》 job_id={rec['job_id']} 目录={rec['bundle_dir']}（含 DELIVERY.md 与图片）。"
            )

        if self._infra_tier() == "L3_ssh_bridge":
            encoded_imgs = [base64.b64encode(raw).decode("ascii") for raw, _e, _m in decoded]
            try:
                return self._ssh_bridge_call(
                    {
                        "action": "push_tietu",
                        "account_id": account_id,
                        "account_name": account_name,
                        "meta": meta,
                        "args": {
                            "title": title,
                            "content": content,
                            "author": author,
                            "images": encoded_imgs,
                        },
                    }
                )
            except WeChatIPWhitelistError as exc:
                rec = self.outbox_store.save_job(
                    account_id, account_name, "tietu", "pending_ip", payload, decoded,
                    detected_ip=exc.detected_ip, error_detail=str(exc),
                )
                return self._format_40164_msg(rec)

        try:
            media_id = self._send_tietu_direct(account_id, account_name, payload, decoded)
        except WeChatIPWhitelistError as exc:
            rec = self.outbox_store.save_job(
                account_id,
                account_name,
                "tietu",
                "pending_ip",
                payload,
                decoded,
                detected_ip=exc.detected_ip,
                error_detail=str(exc),
            )
            return self._format_40164_msg(rec)

        return (
            f"贴图草稿已建：账号【{account_name}】（{account_id}） "
            f"标题《{title}》 media_id={media_id} 图片{len(decoded)}张。"
            f"只建草稿未发表，标签标蓝/合集/AI声明/发表请用户手动。"
        )

    def push_article(self, account_id, meta, args, allow_local_files=False, export_only=False):
        account_name = meta.get("name", account_id)
        modes = meta.get("content_modes") or []
        if "article" not in modes:
            raise ValueError(f"账号【{account_name}】（{account_id}）未启用长图文（article）形态，当前允许：{modes}")
        cfg = meta.get("article") if isinstance(meta.get("article"), dict) else {}
        title_max = min(int(cfg.get("title_max_len", 64)), 64)
        digest_max = min(int(cfg.get("digest_max_len", 120)), 120)
        max_images = min(int(cfg.get("max_images", 20)), 20)

        title = (args.get("title") or "").strip()
        author = (args.get("author") or "").strip()
        digest = (args.get("digest") or "").strip()
        content = args.get("content_html") or ""
        images = args.get("images") or []
        source_url = (args.get("content_source_url") or "").strip()

        if not title or len(title) > title_max:
            raise ValueError(f"标题须为 1-{title_max} 字，当前 {len(title)} 字")
        if len(author) > 16:
            raise ValueError(f"作者须 ≤16 字，当前 {len(author)} 字")
        if len(digest) > digest_max:
            raise ValueError(f"摘要须 ≤{digest_max} 字，当前 {len(digest)} 字")
        if not content.strip():
            raise ValueError("content_html 为空")
        if len(content) > 200000:
            raise ValueError(f"content_html 过长（{len(content)} 字符）")
        if not isinstance(images, list):
            raise ValueError("images 须为图片引用数组")
        if len(images) > max_images:
            raise ValueError(f"内嵌图上限 {max_images} 张，当前 {len(images)} 张")

        placeholders = sorted({int(n) for n in re.findall(r"\{\{img(\d+)\}\}", content)})
        if placeholders != list(range(1, len(images) + 1)):
            raise ValueError(
                f"占位符与 images 不一致：正文占位符 {placeholders}，images {len(images)} 张，"
                f"须为 {{{{img1}}}}..{{{{img{len(images)}}}}} 一一对应"
            )

        cover = resolve_image_ref(
            args.get("cover_base64"),
            "封面图",
            MAX_COVER_BYTES,
            asset_store=self.asset_store,
            allow_local_files=allow_local_files,
        )
        decoded = [
            resolve_image_ref(
                val,
                f"内嵌图{i + 1}",
                MAX_INLINE_BYTES,
                asset_store=self.asset_store,
                allow_local_files=allow_local_files,
            )
            for i, val in enumerate(images)
        ]
        payload = {
            "title": title,
            "author": author,
            "digest": digest,
            "content_html": content,
            "content_source_url": source_url,
        }

        if export_only or self._infra_tier() == "L0_local_export":
            rec = self.outbox_store.save_job(
                account_id, account_name, "article", "exported", payload, decoded, cover=cover
            )
            return (
                f"已导出本地成品包（L0 免 API 模式）：账号【{account_name}】（{account_id}） "
                f"标题《{title}》 job_id={rec['job_id']} 目录={rec['bundle_dir']}（含 DELIVERY.md 与图片）。"
            )

        if self._infra_tier() == "L3_ssh_bridge":
            encoded_cover = base64.b64encode(cover[0]).decode("ascii")
            encoded_imgs = [base64.b64encode(raw).decode("ascii") for raw, _e, _m in decoded]
            try:
                return self._ssh_bridge_call(
                    {
                        "action": "push_article",
                        "account_id": account_id,
                        "account_name": account_name,
                        "meta": meta,
                        "args": {
                            "title": title,
                            "author": author,
                            "digest": digest,
                            "content_html": content,
                            "content_source_url": source_url,
                            "cover_base64": encoded_cover,
                            "images": encoded_imgs,
                        },
                    }
                )
            except WeChatIPWhitelistError as exc:
                rec = self.outbox_store.save_job(
                    account_id, account_name, "article", "pending_ip", payload, decoded,
                    cover=cover, detected_ip=exc.detected_ip, error_detail=str(exc),
                )
                return self._format_40164_msg(rec)

        try:
            media_id = self._send_article_direct(account_id, payload, cover, decoded)
        except WeChatIPWhitelistError as exc:
            rec = self.outbox_store.save_job(
                account_id,
                account_name,
                "article",
                "pending_ip",
                payload,
                decoded,
                cover=cover,
                detected_ip=exc.detected_ip,
                error_detail=str(exc),
            )
            return self._format_40164_msg(rec)

        return (
            f"长文草稿已建：账号【{account_name}】（{account_id}） "
            f"标题《{title}》 media_id={media_id} 内嵌图{len(decoded)}张。"
            f"只建草稿未发表，合集/AI声明/发表请用户手动。"
        )

    def flush_outbox(self, account_id, store, job_id=None):
        """Idempotently retry pending_ip / failed outbox jobs without re-running LLM/image gen."""
        if job_id:
            jobs = [self.outbox_store.get_job(account_id, job_id)]
        else:
            jobs = [
                j
                for j in self.outbox_store.list_jobs(account_id=account_id)
                if j.get("status") in ("pending_ip", "failed")
            ]

        results = []
        for rec in jobs:
            jid = rec["job_id"]
            if rec.get("status") == "pushed":
                results.append({"job_id": jid, "status": "skipped_already_pushed", "media_id": rec.get("media_id", "")})
                continue
            bdir = rec["bundle_dir"]
            images = []
            for fn in rec.get("image_files") or []:
                raw = open(os.path.join(bdir, fn), "rb").read()
                ext, mime = detect_image_type(raw)
                images.append((raw, ext, mime))
            cover = None
            if rec.get("cover_file"):
                raw = open(os.path.join(bdir, rec["cover_file"]), "rb").read()
                ext, mime = detect_image_type(raw)
                cover = (raw, ext, mime)
            try:
                if rec["kind"] == "tietu":
                    mid = self._send_tietu_direct(account_id, rec["account_name"], rec["payload"], images)
                else:
                    mid = self._send_article_direct(account_id, rec["payload"], cover, images)
                self.outbox_store.update_job(account_id, jid, status="pushed", media_id=mid, error_detail="")
                store.append_account_log(
                    account_id,
                    "daily_log.md",
                    f"Outbox 补推成功：job_id={jid} 标题《{rec['payload'].get('title', '')}》 media_id={mid}",
                )
                results.append({"job_id": jid, "status": "pushed", "media_id": mid})
            except WeChatIPWhitelistError as exc:
                self.outbox_store.update_job(
                    account_id, jid, status="pending_ip", detected_ip=exc.detected_ip, error_detail=str(exc)
                )
                results.append({"job_id": jid, "status": "pending_ip", "detected_ip": exc.detected_ip, "error": str(exc)})
            except Exception as exc:
                self.outbox_store.update_job(account_id, jid, status="failed", error_detail=str(exc))
                results.append({"job_id": jid, "status": "failed", "error": str(exc)})

        return results
