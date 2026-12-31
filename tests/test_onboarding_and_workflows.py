import json
import shutil
import tempfile
import unittest

from wechat_ops_mcp.mcp_server import MCPDispatcher
from wechat_ops_mcp.paths import WorkspacePaths


class TestOnboardingAndReadonly(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_onboard_")
        self.paths = WorkspacePaths(home_dir=self.tmp)
        self.disp = MCPDispatcher(paths=self.paths)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _call(self, name, args=None, disp=None):
        d = disp or self.disp
        res = d.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})
        return res["result"]["content"][0]["text"], res["result"]["isError"]

    def test_mcp_onboarding_and_platform_agnostic_run_instructions(self):
        txt, is_err = self._call("list_domain_presets")
        self.assertFalse(is_err)
        ids = [p["id"] for p in json.loads(txt)["presets"]]
        self.assertIn("tech-indie", ids)
        self.assertIn("lifestyle-travel", ids)

        _, is_err = self._call(
            "upsert_account_config",
            {
                "account_id": "tech-demo",
                "name": "科技示例",
                "preset": "tech-indie",
                "description": "科技信息差示例",
                "schedule_mode": "shifts",
                "image_policy": "server_generate",
            },
        )
        self.assertFalse(is_err)

        _, is_err = self._call(
            "upsert_account_config",
            {
                "account_id": "life-demo",
                "name": "生活示例",
                "preset": "lifestyle-travel",
                "focus_regions": ["成都", "川西"],
                "schedule_mode": "weekly",
                "image_policy": "local_file",
            },
        )
        self.assertFalse(is_err)

        status_txt, is_err = self._call("onboarding_status")
        self.assertFalse(is_err)
        status = json.loads(status_txt)
        self.assertEqual(status["delivery_mode"], "local_export")
        self.assertNotIn("host_archetypes", status)
        self.assertNotIn("workflows_compiled", status)

        inst_srv, is_err = self._call("get_run_instructions", {"account_id": "tech-demo", "shift": "morning"})
        self.assertFalse(is_err)
        self.assertIn("asset://", inst_srv)
        self.assertIn("generate_image", inst_srv)

        inst_local, is_err = self._call("get_run_instructions", {"account_id": "life-demo"})
        self.assertFalse(is_err)
        self.assertIn("file://", inst_local)

    def test_readonly_config_locks_mutations(self):
        self._call("upsert_account_config", {"account_id": "demo", "name": "Demo"})
        ro_disp = MCPDispatcher(paths=self.paths, readonly_config=True)
        txt, is_err = self._call("upsert_account_config", {"account_id": "demo2", "name": "Demo2"}, disp=ro_disp)
        self.assertTrue(is_err)
        self.assertIn("MCP_READONLY_CONFIG", txt)

        txt2, is_err2 = self._call(
            "apply_rule_update",
            {"account_id": "demo", "target": "profile_params", "updates": {"persona": "x"}},
            disp=ro_disp,
        )
        self.assertTrue(is_err2)
        self.assertIn("MCP_READONLY_CONFIG", txt2)


if __name__ == "__main__":
    unittest.main()
