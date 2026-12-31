import base64
import json
import os
import shutil
import tempfile
import unittest
import unittest.mock as mock

from wechat_ops_mcp.image_gen import AssetStore, ImageGenerator
from wechat_ops_mcp.paths import WorkspacePaths
from wechat_ops_mcp.wechat_client import resolve_image_ref

MINI_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)
MINI_PNG_B64 = base64.b64encode(MINI_PNG).decode("ascii")


class _FakeResp:
    def __init__(self, raw_bytes):
        self._raw = raw_bytes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return self._raw if n < 0 else self._raw[:n]


def _fake_urlopen(req, timeout=45):
    url = req.full_url
    if url == "https://cdn.example.com/test.png":
        return _FakeResp(MINI_PNG)
    body = json.loads((req.data or b"{}").decode("utf-8"))
    if url.endswith("/v1/images/generations"):
        if "url_mode" in body.get("prompt", ""):
            return _FakeResp(json.dumps({"data": [{"url": "https://cdn.example.com/test.png"}]}).encode("utf-8"))
        return _FakeResp(json.dumps({"data": [{"b64_json": MINI_PNG_B64}]}).encode("utf-8"))
    if url.endswith(":predict"):
        return _FakeResp(json.dumps({"predictions": [{"bytesBase64Encoded": MINI_PNG_B64}]}).encode("utf-8"))
    if url.endswith(":generateContent"):
        payload = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": MINI_PNG_B64}}]}}]}
        return _FakeResp(json.dumps(payload).encode("utf-8"))
    raise AssertionError(f"Unexpected mocked URL: {url}")


class TestMediaAndImageGen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_media_")
        self.paths = WorkspacePaths(home_dir=self.tmp)
        self.asset_store = AssetStore(self.paths.tmp_assets_dir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_image_ref_all_modes_and_local_file_guard(self):
        # 1. asset://
        ref, _ = self.asset_store.put(MINI_PNG, ".png", "image/png")
        raw, ext, mime = resolve_image_ref(ref, "img", 1024 * 1024, asset_store=self.asset_store)
        self.assertEqual(raw, MINI_PNG)
        self.assertEqual((ext, mime), (".png", "image/png"))

        # 2. https URL (mocked)
        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            raw2, ext2, _ = resolve_image_ref("https://cdn.example.com/test.png", "img", 1024 * 1024)
        self.assertEqual(raw2, MINI_PNG)
        self.assertEqual(ext2, ".png")

        # 3. file:// allowed when enabled, hard-blocked when disabled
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

        # 4. base64 valid + clear hint on invalid base64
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
                        "oa": {"type": "openai_compat", "base_url": "https://img.example.com/v1", "model": "gpt-image-1"},
                        "gem": {"type": "gemini", "base_url": "https://gem.example.com", "model": "gemini-2.5-flash-image"},
                        "imgn": {"type": "gemini", "base_url": "https://gem.example.com", "model": "imagen-3.0-generate-002"},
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

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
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


if __name__ == "__main__":
    unittest.main()
