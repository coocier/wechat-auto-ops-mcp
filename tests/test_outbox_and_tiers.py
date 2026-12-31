import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlparse

from wechat_ops_mcp.account_store import AccountStore
from wechat_ops_mcp.paths import WorkspacePaths
from wechat_ops_mcp.wechat_client import WeChatClient, extract_40164_ip

MINI_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

SAMPLE_CONTENT = "第一段测试内容，用来说明核心变化与具体数字。\n\n第二段继续补充背景与影响范围，避免空话套话。\n\n第三段抛出自然问题：你会怎么选？ #测试标签"


class _FakeHTTPResponse:
    def __init__(self, payload_obj):
        self._raw = json.dumps(payload_obj).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return self._raw if n < 0 else self._raw[:n]


class _FakeOpener:
    def __init__(self, state):
        self.state = state

    def open(self, req, timeout=60):
        u = urlparse(req.full_url)
        headers = {k.lower(): v for k, v in req.header_items()}
        if u.path == "/cgi-bin/token":
            if self.state.get("fail_40164"):
                return _FakeHTTPResponse(
                    {"errcode": 40164, "errmsg": "invalid ip 112.64.99.88 ipv6 ::ffff:112.64.99.88, not in whitelist"}
                )
            return _FakeHTTPResponse({"access_token": "tok_ok", "expires_in": 7200})
        if u.path == "/cgi-bin/draft/count":
            return _FakeHTTPResponse({"total_count": 2})
        if self.state.get("require_relay") and headers.get("x-relay-token") != self.state["require_relay"]:
            return _FakeHTTPResponse({"errcode": 403, "errmsg": "bad relay"})
        if u.path == "/cgi-bin/material/add_material":
            return _FakeHTTPResponse({"media_id": "perm_1"})
        if u.path == "/cgi-bin/draft/add":
            self.state["draft_adds"] += 1
            return _FakeHTTPResponse({"media_id": f"draft_ok_{self.state['draft_adds']}"})
        return _FakeHTTPResponse({"errcode": 404, "errmsg": "not found"})


class TestOutboxAndDeliveryModes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_outbox_")
        self.paths = WorkspacePaths(home_dir=self.tmp)
        self.store = AccountStore(paths=self.paths)
        self.store.upsert_account_config({"account_id": "demo", "name": "Demo 号", "content_modes": ["tietu", "article"]})
        self.state = {"fail_40164": False, "draft_adds": 0}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_client(self, **kwargs):
        wx = WeChatClient(paths=self.paths, **kwargs)
        wx._build_opener = lambda proxy_url: _FakeOpener(self.state)
        return wx

    def test_extract_40164_ip(self):
        self.assertEqual(
            extract_40164_ip("invalid ip 203.0.113.42, not in whitelist"), "203.0.113.42"
        )

    def test_local_export_mode(self):
        self.paths.save_global_config({"delivery_mode": "local_export"})
        wx = self._make_client()
        meta = self.store.get_account_meta("demo")
        msg = wx.push_tietu("demo", meta, {"title": "本地导出测试", "content": SAMPLE_CONTENT, "image_base64": MINI_PNG_B64})
        self.assertIn("local_export 模式", msg)
        jobs = wx.outbox_store.list_jobs("demo", status="exported")
        self.assertEqual(len(jobs), 1)
        self.assertTrue(os.path.isfile(os.path.join(jobs[0]["bundle_dir"], "DELIVERY.md")))
        self.assertTrue(os.path.isfile(os.path.join(jobs[0]["bundle_dir"], "img_1.png")))

    def test_direct_40164_pending_and_idempotent_flush(self):
        self.paths.save_global_config({"delivery_mode": "direct"})
        self.paths.save_secrets({"accounts": {"demo": {"appid": "wx1", "secret": "sec1"}}, "image_providers": {}})
        self.state["fail_40164"] = True

        wx = self._make_client()
        meta = self.store.get_account_meta("demo")
        msg = wx.push_tietu("demo", meta, {"title": "白名单拦截测试", "content": SAMPLE_CONTENT, "image_base64": MINI_PNG_B64})
        self.assertIn("112.64.99.88", msg)
        self.assertIn("wechat-ops flush", msg)
        pending = wx.outbox_store.list_jobs("demo", status="pending_ip")
        self.assertEqual(len(pending), 1)
        jid = pending[0]["job_id"]

        # Whitelist fixed -> flush succeeds once, second flush is idempotent no-op
        self.state["fail_40164"] = False
        r1 = wx.flush_outbox("demo", self.store)
        self.assertEqual(r1[0]["status"], "pushed")
        self.assertEqual(r1[0]["media_id"], "draft_ok_1")
        self.assertEqual(self.state["draft_adds"], 1)

        r2 = wx.flush_outbox("demo", self.store, job_id=jid)
        self.assertEqual(r2[0]["status"], "skipped_already_pushed")
        self.assertEqual(self.state["draft_adds"], 1)

        daily_log = self.store.read_account_file("demo", os.path.join("logs", "daily_log.md"))
        self.assertIn("draft_ok_1", daily_log)

    def test_direct_relay_header_sent(self):
        self.paths.save_global_config({"delivery_mode": "direct", "wechat_api_base": "https://wx-relay.internal"})
        self.paths.save_secrets(
            {"accounts": {"demo": {"appid": "wx1", "secret": "sec1", "relay_token": "tok_relay"}}, "image_providers": {}}
        )
        self.state["require_relay"] = "tok_relay"
        wx = self._make_client()
        meta = self.store.get_account_meta("demo")
        msg = wx.push_tietu("demo", meta, {"title": "Relay 测试", "content": SAMPLE_CONTENT, "image_base64": MINI_PNG_B64})
        self.assertIn("media_id=draft_ok_1", msg)

    def test_ssh_bridge_remote_push_no_secret_on_caller(self):
        # Caller side (e.g. Muse) holds NO WeChat AppSecret at all.
        self.paths.save_global_config(
            {
                "delivery_mode": "ssh_bridge",
                "ssh_bridge": {"host": "vps.example.com", "user": "ops", "port": 2222},
            }
        )
        if os.path.isfile(self.paths.secrets_file):
            os.remove(self.paths.secrets_file)

        captured_cmd = []

        # Invoke remote-push logic directly in-process via fake ssh_runner + mocked WeChat opener
        vps_home = tempfile.mkdtemp(prefix="wxops_vps_")
        try:
            vps_paths = WorkspacePaths(home_dir=vps_home)
            vps_paths.save_global_config({"delivery_mode": "direct"})
            vps_paths.save_secrets({"accounts": {"demo": {"appid": "wx1", "secret": "sec1"}}, "image_providers": {}})

            def fake_ssh_runner(cmd, stdin_text):
                captured_cmd.extend(cmd)
                req = json.loads(stdin_text)
                vps_wx = WeChatClient(paths=vps_paths, force_direct=True)
                vps_wx._build_opener = lambda proxy_url: _FakeOpener(self.state)
                msg = vps_wx.push_tietu(req["account_id"], req["meta"], req["args"], allow_local_files=False)
                return json.dumps({"ok": True, "message": msg}, ensure_ascii=False)

            local_png = os.path.join(self.tmp, "muse_cover.png")
            with open(local_png, "wb") as f:
                f.write(base64.b64decode(MINI_PNG_B64))

            wx = WeChatClient(paths=self.paths, ssh_runner=fake_ssh_runner)
            self.assertTrue(wx.has_credentials("demo"))
            meta = self.store.get_account_meta("demo")
            msg = wx.push_tietu(
                "demo",
                meta,
                {"title": "Muse SSH 桥接测试", "content": SAMPLE_CONTENT, "image_base64": local_png},
                allow_local_files=True,
            )
            self.assertIn("media_id=draft_ok_1", msg)
            self.assertIn("ops@vps.example.com", captured_cmd)
            self.assertIn("2222", captured_cmd)
            self.assertFalse(os.path.isfile(self.paths.secrets_file))

            # Also verify real `wechat-ops remote-push` rejects missing action cleanly
            root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            env = dict(os.environ)
            env["PYTHONPATH"] = os.path.join(root_dir, "src")
            proc = subprocess.run(
                [sys.executable, "-m", "wechat_ops_mcp", "--home", vps_home, "remote-push"],
                input=json.dumps({"action": "bad_op", "account_id": "demo"}),
                text=True,
                capture_output=True,
                env=env,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("未知 remote-push action", proc.stdout)
        finally:
            shutil.rmtree(vps_home, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
