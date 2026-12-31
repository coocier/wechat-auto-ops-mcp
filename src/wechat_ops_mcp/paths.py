"""Workspace and built-in package asset path resolution (stdlib only)."""
import json
import os
import time

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(PACKAGE_DIR, "assets")
BUILTIN_SHARED_DIR = os.path.join(ASSETS_DIR, "shared")
BUILTIN_PRESETS_DIR = os.path.join(ASSETS_DIR, "presets")
BUILTIN_TEMPLATES_DIR = os.path.join(ASSETS_DIR, "templates")

DEFAULT_HOME = os.path.join(os.path.expanduser("~"), ".wechat-ops-mcp")

VALID_DELIVERY_MODES = ("local_export", "direct", "ssh_bridge")
VALID_IMAGE_POLICIES = ("host_native", "server_generate", "local_file", "manual_photo")


def now_str(ts=None):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime((ts if ts is not None else time.time()) + 8 * 3600))


def today_str(ts=None):
    return time.strftime("%Y-%m-%d", time.gmtime((ts if ts is not None else time.time()) + 8 * 3600))


class WorkspacePaths:
    """Separates read-only package assets from mutable user data directory."""

    def __init__(self, home_dir=None, ops_dir=None):
        resolved_home = (
            home_dir
            if home_dir is not None
            else os.environ.get("WECHAT_OPS_HOME", DEFAULT_HOME)
        )
        self.home_dir = os.path.abspath(os.path.expanduser(resolved_home))

        if ops_dir is not None:
            self.ops_dir = os.path.abspath(os.path.expanduser(ops_dir))
        elif os.environ.get("WECHAT_OPS_DIR"):
            self.ops_dir = os.path.abspath(os.path.expanduser(os.environ["WECHAT_OPS_DIR"]))
        else:
            self.ops_dir = os.path.join(self.home_dir, "ops")

        self.accounts_dir = os.path.join(self.ops_dir, "accounts")
        self.shared_overrides_dir = os.path.join(self.ops_dir, "shared", "overrides")
        self.config_file = os.path.join(self.home_dir, "config.json")
        self.secrets_dir = os.path.join(self.home_dir, "secrets")
        self.secrets_file = os.path.expanduser(
            os.environ.get("WECHAT_SECRETS_FILE") or os.path.join(self.secrets_dir, "mcp_accounts.json")
        )
        self.outbox_dir = os.path.join(self.home_dir, "outbox")
        self.tmp_assets_dir = os.path.join(self.home_dir, "tmp_assets")

    def ensure_dirs(self):
        for d in (
            self.home_dir,
            self.accounts_dir,
            self.shared_overrides_dir,
            self.secrets_dir,
            self.outbox_dir,
            self.tmp_assets_dir,
        ):
            os.makedirs(d, exist_ok=True)
        try:
            os.chmod(self.secrets_dir, 0o700)
        except OSError:
            pass

    def load_global_config(self):
        defaults = {
            "delivery_mode": "local_export",
            "wechat_api_base": "https://api.weixin.qq.com",
            "wechat_proxy_url": "",
            "ssh_bridge": {
                "host": "",
                "user": "",
                "port": 22,
                "key_path": "",
                "remote_cmd": "wechat-ops remote-push",
                "remote_home": "",
            },
            "image_gen": {
                "enabled": False,
                "default_provider": "",
                "providers": {},
            },
        }
        if not os.path.isfile(self.config_file):
            return defaults
        try:
            with open(self.config_file, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return defaults
        if not isinstance(data, dict):
            return defaults
        merged = dict(defaults)
        for key in ("delivery_mode", "wechat_api_base", "wechat_proxy_url", "ssh_bridge", "image_gen"):
            if key in data:
                merged[key] = data[key]
        if merged.get("delivery_mode") not in VALID_DELIVERY_MODES:
            merged["delivery_mode"] = defaults["delivery_mode"]
        if not isinstance(merged.get("ssh_bridge"), dict):
            merged["ssh_bridge"] = dict(defaults["ssh_bridge"])
        else:
            sb = dict(defaults["ssh_bridge"])
            sb.update(merged["ssh_bridge"])
            merged["ssh_bridge"] = sb
        if not isinstance(merged.get("image_gen"), dict):
            merged["image_gen"] = dict(defaults["image_gen"])
        else:
            ig = dict(defaults["image_gen"])
            ig.update(merged["image_gen"])
            merged["image_gen"] = ig
        return merged

    def save_global_config(self, cfg):
        self.ensure_dirs()
        tmp = self.config_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.config_file)
        return self.config_file

    def load_secrets(self):
        if not os.path.isfile(self.secrets_file):
            return {"accounts": {}, "image_providers": {}}
        try:
            with open(self.secrets_file, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            raise RuntimeError(f"无法解析凭证文件 {os.path.basename(self.secrets_file)}: {exc}")
        if not isinstance(data, dict):
            raise RuntimeError("凭证文件顶层必须是 JSON 对象")
        # Support either {"accounts": {...}, "image_providers": {...}} or flat account map
        if "accounts" in data or "image_providers" in data:
            return {
                "accounts": data.get("accounts") if isinstance(data.get("accounts"), dict) else {},
                "image_providers": (
                    data.get("image_providers") if isinstance(data.get("image_providers"), dict) else {}
                ),
            }
        return {"accounts": data, "image_providers": {}}

    def save_secrets(self, data):
        parent = os.path.dirname(self.secrets_file)
        os.makedirs(parent, exist_ok=True)
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass
        tmp = self.secrets_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.secrets_file)
        return self.secrets_file
