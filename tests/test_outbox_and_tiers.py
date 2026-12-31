import base64
import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from wechat_ops_mcp.account_store import AccountStore
from wechat_ops_mcp.paths import WorkspacePaths
from wechat_ops_mcp.wechat_client import WeChatClient, extract_40164_ip

MINI_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

SAMPLE_CONTENT = "第一段测试内容，用来说明核心变化与具体数字。\n\n第二段继续补充背景与影响范围，避免空话套话。\n\n第三段抛出自然问题：你会怎么选？ #测试标签"


def _make_mock_wx(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _json(self, code, obj):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            if u.path == "/cgi-bin/token":
                if state.get("fail_40164"):
                    return self._json(
                        200, {"errcode": 40164, "errmsg": "invalid ip 112.64.99.88 ipv6 ::ffff:112.64.99.88, not in whitelist"}
                    )
                return self._json(200, {"access_token": "tok_ok", "expires_in": 7200})
            if u.path == "/cgi-bin/draft/count":
                return self._json(200, {"total_count": 2})
            self._json(404, {})

        def do_POST(self):
            u = urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(n)
            if state.get("require_relay") and self.headers.get("X-Relay-Token") != state["require_relay"]:
                return self._json(403, {"errcode": 403, "errmsg": "bad relay"})
            if u.path == "/cgi-bin/material/add_material":
                return self._json(200, {"media_id": "perm_1"})
            if u.path == "/cgi-bin/draft/add":
                state["draft_adds"] += 1
                return self._json(200, {"media_id": f"draft_ok_{state['draft_adds']}"})
            self._json(404, {})

    return Handler


class TestOutboxAndTiers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_outbox_")
        self.paths = WorkspacePaths(home_dir=self.tmp)
        self.store = AccountStore(paths=self.paths)
        self.store.upsert_account_config({"account_id": "demo", "name": "Demo 号", "content_modes": ["tietu", "article"]})
        self.state = {"fail_40164": False, "draft_adds": 0}
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_mock_wx(self.state))
        self.port = self.srv.server_port
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_extract_40164_ip(self):
        self.assertEqual(
            extract_40164_ip("invalid ip 203.0.113.42, not in whitelist"), "203.0.113.42"
        )

    def test_l0_local_export(self):
        self.paths.save_global_config({"infra_tier": "L0_local_export"})
        wx = WeChatClient(paths=self.paths)
        meta = self.store.get_account_meta("demo")
        msg = wx.push_tietu("demo", meta, {"title": "本地导出测试", "content": SAMPLE_CONTENT, "image_base64": MINI_PNG_B64})
        self.assertIn("L0 免 API 模式", msg)
        jobs = wx.outbox_store.list_jobs("demo", status="exported")
        self.assertEqual(len(jobs), 1)
        self.assertTrue(os.path.isfile(os.path.join(jobs[0]["bundle_dir"], "DELIVERY.md")))
        self.assertTrue(os.path.isfile(os.path.join(jobs[0]["bundle_dir"], "img_1.png")))

    def test_l1_40164_pending_and_idempotent_flush(self):
        self.paths.save_global_config(
            {"infra_tier": "L1_local_direct", "wechat_api_base": f"http://127.0.0.1:{self.port}"}
        )
        self.paths.save_secrets({"accounts": {"demo": {"appid": "wx1", "secret": "sec1"}}, "image_providers": {}})
        self.state["fail_40164"] = True

        wx = WeChatClient(paths=self.paths)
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

    def test_relay_header_sent(self):
        self.paths.save_global_config({"infra_tier": "L3_relay", "wechat_api_base": f"http://127.0.0.1:{self.port}"})
        self.paths.save_secrets(
            {"accounts": {"demo": {"appid": "wx1", "secret": "sec1", "relay_token": "tok_relay"}}, "image_providers": {}}
        )
        self.state["require_relay"] = "tok_relay"
        wx = WeChatClient(paths=self.paths)
        meta = self.store.get_account_meta("demo")
        msg = wx.push_tietu("demo", meta, {"title": "Relay 测试", "content": SAMPLE_CONTENT, "image_base64": MINI_PNG_B64})
        self.assertIn("media_id=draft_ok_1", msg)


if __name__ == "__main__":
    unittest.main()
