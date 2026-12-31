import base64
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from wechat_ops_mcp.paths import WorkspacePaths

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")

MINI_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

SAMPLE_CONTENT = (
    "第一段测试内容，用来验证核心 stdio MCP 独立运行。\n\n"
    "第二段补充细节说明，确认本地磁盘图片路径直传零 Base64。\n\n"
    "第三段自然收尾：你平时怎么用？ #测试标签"
)


class TestStdioAndCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_stdio_")
        self.home = os.path.join(self.tmp, "home")
        self.paths = WorkspacePaths(home_dir=self.home)
        self.env = dict(os.environ)
        self.env["PYTHONPATH"] = SRC_DIR
        self.env["WECHAT_OPS_HOME"] = self.home

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run_cli(self, args, stdin_text=None):
        return subprocess.run(
            [sys.executable, "-m", "wechat_ops_mcp"] + args,
            env=self.env,
            input=stdin_text,
            capture_output=True,
            text=True,
        )

    def test_cli_core_lifecycle_smoke(self):
        # 1. Cold-start doctor
        r1 = self._run_cli(["doctor", "--offline"])
        self.assertEqual(r1.returncode, 0, r1.stderr + r1.stdout)
        self.assertIn("0 账号冷启动", r1.stdout)
        self.assertIn("local_export", r1.stdout)

        # 2. Add account + doctor --rules
        r2 = self._run_cli(
            [
                "add-account", "cli-demo",
                "--name", "CLI 示例号", "--preset", "tech-indie", "--modes", "tietu,article",
            ]
        )
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)

        r3 = self._run_cli(["doctor", "--offline", "--rules"])
        self.assertEqual(r3.returncode, 0, r3.stderr + r3.stdout)
        self.assertIn("[PASS] accounts", r3.stdout)
        self.assertIn("[PASS] rules:cli-demo", r3.stdout)
        self.assertNotIn("workflows", r3.stdout)

        # 3. rules show / audit
        r4 = self._run_cli(["rules", "audit", "cli-demo"])
        self.assertEqual(r4.returncode, 0, r4.stderr + r4.stdout)
        self.assertTrue(json.loads(r4.stdout)["healthy"])

    def test_stdio_jsonrpc_end_to_end_and_account_lock(self):
        self._run_cli(
            [
                "add-account", "acct-a",
                "--name", "账号A", "--preset", "tech-indie", "--modes", "tietu,article",
                "--image-policy", "local_file",
            ]
        )
        self._run_cli(["add-account", "acct-b", "--name", "账号B", "--preset", "general"])
        self.paths.save_global_config({"delivery_mode": "local_export"})

        local_png = os.path.join(self.tmp, "cover.png")
        with open(local_png, "wb") as f:
            f.write(base64.b64decode(MINI_PNG_B64))

        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "get_effective_rules", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "push_wechat_tietu",
                    "arguments": {"title": "stdio 端到端", "content": SAMPLE_CONTENT, "image_base64": local_png},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "get_status", "arguments": {"account_id": "acct-b"}},
            },
        ]
        stdin_data = "\n".join(json.dumps(r, ensure_ascii=False) for r in requests) + "\n"
        proc = self._run_cli(["serve", "--stdio", "--account", "acct-a"], stdin_text=stdin_data)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

        responses = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
        by_id = {r["id"]: r for r in responses}
        self.assertEqual(len(by_id), 5)

        # initialize
        self.assertIn("acct-a", by_id[1]["result"]["instructions"])
        # tools/list should contain 33 core tools and no workflow compiler
        tool_names = [t["name"] for t in by_id[2]["result"]["tools"]]
        self.assertEqual(len(tool_names), 33)
        self.assertNotIn("compile_automation_workflows", tool_names)
        self.assertIn("generate_image", tool_names)
        # get_effective_rules works without explicit account_id because session is locked
        self.assertFalse(by_id[3]["result"]["isError"])
        self.assertIn("账号A", by_id[3]["result"]["content"][0]["text"])
        # push_wechat_tietu exports local bundle
        self.assertFalse(by_id[4]["result"]["isError"])
        push_txt = by_id[4]["result"]["content"][0]["text"]
        self.assertIn("local_export", push_txt)
        self.assertIn("job_id=", push_txt)
        # cross-account call is hard-blocked
        self.assertTrue(by_id[5]["result"]["isError"])
        self.assertIn("跨账号拦截", by_id[5]["result"]["content"][0]["text"])

    def test_set_secret_writes_0600(self):
        self._run_cli(["init"])
        r = self._run_cli(
            ["set-secret", "--account", "my-tech-account", "--appid", "wx123456", "--secret-stdin"],
            stdin_text="hidden_sec_xyz\n",
        )
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertNotIn("hidden_sec_xyz", r.stdout)
        self.assertEqual(stat.S_IMODE(os.stat(self.paths.secrets_file).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
