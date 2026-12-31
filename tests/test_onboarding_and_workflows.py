import json
import os
import shutil
import tempfile
import unittest

from wechat_ops_mcp.mcp_server import MCPDispatcher
from wechat_ops_mcp.paths import WorkspacePaths


class TestOnboardingAndWorkflows(unittest.TestCase):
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

    def test_mcp_onboarding_and_compile_three_archetypes(self):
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

        wf_txt, is_err = self._call(
            "compile_automation_workflows",
            {"base_url": "https://mcp.example.org", "archetypes": ["muse", "computer_use", "cloud_remote", "local_agent"]},
        )
        self.assertFalse(is_err)
        wf = json.loads(wf_txt)
        self.assertEqual(sorted(wf["accounts"]), ["life-demo", "tech-demo"])

        # Verify mcpServers JSON
        mcp_json = json.load(open(os.path.join(self.paths.workflows_dir, "clients", "claude-cursor-mcp.json"), encoding="utf-8"))
        self.assertIn("wechat-ops-tech-demo", mcp_json["mcpServers"])
        self.assertIn("--stdio", mcp_json["mcpServers"]["wechat-ops-tech-demo"]["args"])

        # Verify Topology 2 (cloud_remote) prompt enforces asset://
        gem_prompt = open(
            os.path.join(self.paths.workflows_dir, "prompts", "tech-demo_morning_cloud_remote.md"),
            encoding="utf-8",
        ).read()
        self.assertIn("asset://", gem_prompt)
        self.assertIn("generate_image", gem_prompt)

        # Verify Topology 1 (Gemini Computer Use) Feature Map and prompt
        cu_guide = open(
            os.path.join(self.paths.workflows_dir, "clients", "computer-use-cli.md"),
            encoding="utf-8",
        ).read()
        self.assertIn("无需 HTTPS 域名", cu_guide)
        self.assertIn("半自动单次推送", cu_guide)
        self.assertIn("wechat-ops push-tietu tech-demo", cu_guide)
        cu_prompt = open(
            os.path.join(self.paths.workflows_dir, "prompts", "tech-demo_morning_computer_use.md"),
            encoding="utf-8",
        ).read()
        self.assertIn("Gemini Computer Use", cu_prompt)
        self.assertIn("无需公网 HTTPS 域名", cu_prompt)

        # Verify Topology 1 (Muse) cloud-host guide exists and explicitly requires no HTTPS domain
        muse_guide = open(
            os.path.join(self.paths.workflows_dir, "clients", "muse-cloud-host.md"),
            encoding="utf-8",
        ).read()
        self.assertIn("不需要公网 HTTPS 域名", muse_guide)
        self.assertIn("L3_ssh_bridge", muse_guide)
        self.assertIn("出口 IP 是动态不固定的", muse_guide)

        remote_ep = open(
            os.path.join(self.paths.workflows_dir, "clients", "remote-endpoints.md"),
            encoding="utf-8",
        ).read()
        self.assertIn("拓扑 1 用户注意", remote_ep)
        self.assertIn("必须提供公网 HTTPS 域名", remote_ep)
        self.assertIn("gdrive://", remote_ep)

        muse_prompt = open(
            os.path.join(self.paths.workflows_dir, "prompts", "tech-demo_morning_muse.md"),
            encoding="utf-8",
        ).read()
        self.assertIn("Muse 云主机", muse_prompt)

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
