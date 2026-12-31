import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request

from wechat_ops_mcp.account_store import AccountStore
from wechat_ops_mcp.mcp_server import AuthState, create_http_server
from wechat_ops_mcp.paths import WorkspacePaths

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")


class TestHttpAndCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_http_")
        self.paths = WorkspacePaths(home_dir=self.tmp)
        self.store = AccountStore(paths=self.paths)
        self.store.upsert_account_config({"account_id": "acct-a", "name": "账号A"})
        self.auth = AuthState(self.paths)
        self.pw = self.auth.get_password()
        self.srv = create_http_server("127.0.0.1", 0, paths=self.paths, auth=self.auth)
        self.port = self.srv.server_port
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _get_token(self):
        # Register client
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/register",
            data=json.dumps({"redirect_uris": ["http://127.0.0.1/cb"]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        cid = json.loads(urllib.request.urlopen(req).read().decode())["client_id"]

        # Authorize (don't follow redirect)
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        opener = urllib.request.build_opener(NoRedirect)
        form = urllib.parse.urlencode(
            {"client_id": cid, "redirect_uri": "http://127.0.0.1/cb", "password": self.pw}
        ).encode("utf-8")
        try:
            opener.open(urllib.request.Request(f"http://127.0.0.1:{self.port}/authorize", data=form, method="POST"))
            self.fail("Expected 302 redirect")
        except urllib.error.HTTPError as err:
            self.assertEqual(err.code, 302)
            loc = err.headers["Location"]
        code = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["code"][0]

        tok_form = urllib.parse.urlencode({"grant_type": "authorization_code", "code": code}).encode("utf-8")
        tok_resp = json.loads(
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}/token", data=tok_form, method="POST"))
            .read()
            .decode()
        )
        return tok_resp["access_token"]

    def test_chunked_post_keepalive_and_locked_endpoint(self):
        token = self._get_token()
        payload = json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}).encode("utf-8")
        chunk_ext = b";ext=1"
        body = f"{len(payload):x}".encode("ascii") + chunk_ext + b"\r\n" + payload + b"\r\n0\r\nX-Trailer: ok\r\n\r\n"

        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            raw_req = (
                f"POST /mcp/acct-a HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Authorization: Bearer {token}\r\n"
                f"Transfer-Encoding: chunked\r\n"
                f"Content-Type: application/json\r\n"
                f"Connection: close\r\n\r\n"
            ).encode("ascii") + body
            sock.sendall(raw_req)
            resp = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                resp += chunk
        self.assertIn(b"200 OK", resp)
        self.assertIn(b'"id": 10', resp)

    def test_setup_secrets_page_writes_0600(self):
        form = urllib.parse.urlencode(
            {"password": self.pw, "account_id": "acct-a", "appid": "wx999", "secret": "sec_hidden"}
        ).encode("utf-8")
        resp = urllib.request.urlopen(
            urllib.request.Request(f"http://127.0.0.1:{self.port}/setup/secrets", data=form, method="POST")
        ).read().decode("utf-8")
        self.assertIn("已安全写入 0600 凭证文件", resp)
        self.assertNotIn("sec_hidden", resp)
        mode = stat.S_IMODE(os.stat(self.paths.secrets_file).st_mode)
        self.assertEqual(mode, 0o600)

    def test_cli_smoke_add_export_doctor_rules(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = SRC_DIR
        env["WECHAT_OPS_HOME"] = os.path.join(self.tmp, "cli_home")

        r1 = subprocess.run(
            [sys.executable, "-m", "wechat_ops_mcp", "doctor", "--offline"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r1.returncode, 0, r1.stderr + r1.stdout)
        self.assertIn("0 账号冷启动", r1.stdout)

        r2 = subprocess.run(
            [
                sys.executable, "-m", "wechat_ops_mcp", "add-account", "cli-demo",
                "--name", "CLI 示例号", "--preset", "tech-indie", "--modes", "tietu,article",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)

        r3 = subprocess.run(
            [sys.executable, "-m", "wechat_ops_mcp", "export-workflows", "--archetypes", "muse,gemini,local_agent"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r3.returncode, 0, r3.stderr + r3.stdout)

        r4 = subprocess.run(
            [sys.executable, "-m", "wechat_ops_mcp", "doctor", "--offline", "--rules"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r4.returncode, 0, r4.stderr + r4.stdout)
        self.assertIn("[PASS] accounts", r4.stdout)
        self.assertIn("[PASS] workflows", r4.stdout)
        self.assertIn("[PASS] rules:cli-demo", r4.stdout)

    def test_cli_computer_use_local_disk_push_and_log(self):
        import base64

        env = dict(os.environ)
        env["PYTHONPATH"] = SRC_DIR
        cu_home = os.path.join(self.tmp, "cu_home")
        env["WECHAT_OPS_HOME"] = cu_home

        # Seed account
        r_add = subprocess.run(
            [
                sys.executable, "-m", "wechat_ops_mcp", "add-account", "cu-demo",
                "--name", "CU 示例号", "--preset", "tech-indie", "--modes", "tietu,article",
                "--image-policy", "local_file",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_add.returncode, 0, r_add.stderr + r_add.stdout)

        # 1. context command
        r_ctx = subprocess.run(
            [sys.executable, "-m", "wechat_ops_mcp", "context", "cu-demo", "--archetype", "computer_use"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_ctx.returncode, 0, r_ctx.stderr + r_ctx.stdout)
        self.assertIn("Gemini Computer Use", r_ctx.stdout)
        self.assertIn("wechat-ops push-tietu", r_ctx.stdout)

        # 2. push-tietu using local PNG file path (--export-only, 0 HTTPS, 0 Base64)
        local_png = os.path.join(self.tmp, "cover.png")
        with open(local_png, "wb") as f:
            f.write(
                base64.b64decode(
                    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
                )
            )
        body_file = os.path.join(self.tmp, "body.txt")
        with open(body_file, "w", encoding="utf-8") as f:
            f.write("第一段测试内容，验证本机磁盘图片路径直接推送。\n\n第二段补充细节说明，全程零 Base64 膨胀。\n\n第三段提问：你平时怎么用？ #测试")

        r_push = subprocess.run(
            [
                sys.executable, "-m", "wechat_ops_mcp", "push-tietu", "cu-demo",
                "--title", "本机直传测试", "--content-file", body_file, "--image", local_png, "--export-only",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_push.returncode, 0, r_push.stderr + r_push.stdout)
        self.assertIn("已导出本地成品包", r_push.stdout)

        # 3. log append command
        r_log = subprocess.run(
            [sys.executable, "-m", "wechat_ops_mcp", "log", "cu-demo", "daily", "--text", "CU 测试留痕"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_log.returncode, 0, r_log.stderr + r_log.stdout)
        self.assertIn("已追加到 [cu-demo] logs/daily_log.md", r_log.stdout)


if __name__ == "__main__":
    unittest.main()
