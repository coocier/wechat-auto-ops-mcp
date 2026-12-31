import base64
import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from wechat_ops_mcp.image_gen import AssetStore, ImageGenerator
from wechat_ops_mcp.paths import WorkspacePaths
from wechat_ops_mcp.wechat_client import normalize_gdrive_url, resolve_image_ref

MINI_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)
MINI_PNG_B64 = base64.b64encode(MINI_PNG).decode("ascii")


def _make_mock_img_handler():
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
            if self.path == "/test.png":
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(MINI_PNG)))
                self.end_headers()
                self.wfile.write(MINI_PNG)
                return
            self._json(404, {"error": "not found"})

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            if self.path == "/v1/images/generations":
                if "url_mode" in body.get("prompt", ""):
                    return self._json(200, {"data": [{"url": f"http://127.0.0.1:{self.server.server_port}/test.png"}]})
                return self._json(200, {"data": [{"b64_json": MINI_PNG_B64}]})
            if self.path.endswith(":predict"):
                return self._json(200, {"predictions": [{"bytesBase64Encoded": MINI_PNG_B64}]})
            if self.path.endswith(":generateContent"):
                return self._json(
                    200,
                    {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": MINI_PNG_B64}}]}}]},
                )
            self._json(404, {"error": "unknown"})

    return Handler


class TestMediaAndImageGen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_media_")
        self.paths = WorkspacePaths(home_dir=self.tmp)
        self.asset_store = AssetStore(self.paths.tmp_assets_dir)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_mock_img_handler())
        self.port = self.srv.server_port
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_image_ref_all_modes_and_http_file_block(self):
        # 1. asset://
        ref, _ = self.asset_store.put(MINI_PNG, ".png", "image/png")
        raw, ext, mime = resolve_image_ref(ref, "img", 1024 * 1024, asset_store=self.asset_store)
        self.assertEqual(raw, MINI_PNG)
        self.assertEqual((ext, mime), (".png", "image/png"))

        # 2. https/http URL
        raw2, ext2, _ = resolve_image_ref(f"http://127.0.0.1:{self.port}/test.png", "img", 1024 * 1024)
        self.assertEqual(raw2, MINI_PNG)
        self.assertEqual(ext2, ".png")

        # 3. file:// allowed in stdio, hard-blocked in HTTP mode
        local_file = os.path.join(self.tmp, "local.png")
        with open(local_file, "wb") as f:
            f.write(MINI_PNG)
        raw3, _, _ = resolve_image_ref(f"file://{local_file}", "img", 1024 * 1024, allow_local_files=True)
        self.assertEqual(raw3, MINI_PNG)
        raw4, _, _ = resolve_image_ref(local_file, "img", 1024 * 1024, allow_local_files=True)
        self.assertEqual(raw4, MINI_PNG)
        with self.assertRaises(ValueError) as ctx:
            resolve_image_ref(f"file://{local_file}", "img", 1024 * 1024, allow_local_files=False)
        self.assertIn("安全拦截", str(ctx.exception))

        # 4. base64 valid + Shift-Left diagnostic on truncated base64
        raw5, _, _ = resolve_image_ref(MINI_PNG_B64, "img", 1024 * 1024)
        self.assertEqual(raw5, MINI_PNG)
        with self.assertRaises(ValueError) as ctx2:
            resolve_image_ref("not_valid_base64!!!@@@", "img", 1024 * 1024)
        self.assertIn("asset://", str(ctx2.exception))
        self.assertIn("generate_image", str(ctx2.exception))

    def test_server_side_generate_image_openai_and_gemini(self):
        self.paths.save_global_config(
            {
                "image_gen": {
                    "enabled": True,
                    "default_provider": "oa",
                    "providers": {
                        "oa": {"type": "openai_compat", "base_url": f"http://127.0.0.1:{self.port}/v1", "model": "gpt-image-1"},
                        "gem": {"type": "gemini", "base_url": f"http://127.0.0.1:{self.port}", "model": "gemini-2.5-flash-image"},
                        "imgn": {"type": "gemini", "base_url": f"http://127.0.0.1:{self.port}", "model": "imagen-3.0-generate-002"},
                    },
                }
            }
        )
        self.paths.save_secrets(
            {
                "accounts": {},
                "image_providers": {
                    "oa": {"api_key": "sk-test-hidden"},
                    "gem": {"api_key": "gem-test-hidden"},
                    "imgn": {"api_key": "imgn-test-hidden"},
                },
            }
        )
        gen = ImageGenerator(self.paths, asset_store=self.asset_store)

        r1 = gen.generate("a clean poster", provider="oa")
        self.assertTrue(r1["asset_ref"].startswith("asset://"))
        r2 = gen.generate("url_mode poster", provider="oa")
        self.assertTrue(r2["asset_ref"].startswith("asset://"))
        r3 = gen.generate("gemini image", provider="gem")
        self.assertTrue(r3["asset_ref"].startswith("asset://"))
        r4 = gen.generate("imagen image", provider="imgn")
        self.assertTrue(r4["asset_ref"].startswith("asset://"))

        raw, _, _ = self.asset_store.get(r4["asset_ref"])
        self.assertEqual(raw, MINI_PNG)

    def test_gdrive_url_normalization_and_html_guard(self):
        fid = "1AbCdEfGhIjKlMnOpQrStUvWx"
        for src in (
            f"gdrive://{fid}",
            f"https://drive.google.com/file/d/{fid}/view?usp=sharing",
            f"https://drive.google.com/open?id={fid}",
            f"https://drive.google.com/uc?export=download&id={fid}",
        ):
            url, is_gd = normalize_gdrive_url(src)
            self.assertTrue(is_gd)
            self.assertEqual(url, f"https://drive.google.com/uc?export=download&id={fid}")

        plain_url, is_gd2 = normalize_gdrive_url("https://cdn.example.com/pic.png")
        self.assertFalse(is_gd2)
        self.assertEqual(plain_url, "https://cdn.example.com/pic.png")

        # Simulate Google Drive returning an HTML login page instead of image bytes
        import unittest.mock as mock

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def read(self, n=-1):
                return b"<!DOCTYPE html><html><body>Sign in</body></html>"

        with mock.patch("urllib.request.urlopen", return_value=_FakeResp()):
            with self.assertRaises(ValueError) as ctx:
                resolve_image_ref(f"gdrive://{fid}", "封面图", 1024 * 1024)
            self.assertIn("知道链接的任何人可查看", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
