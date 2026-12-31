import json
import os
import tempfile
import unittest

from wechat_ops_mcp.account_store import AccountStore, validate_account_dir, validate_account_id
from wechat_ops_mcp.frontmatter import dump_frontmatter, parse_frontmatter
from wechat_ops_mcp.mcp_server import MCPDispatcher
from wechat_ops_mcp.paths import WorkspacePaths


class TestCoreAndColdStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_core_")
        self.paths = WorkspacePaths(home_dir=self.tmp)
        self.store = AccountStore(paths=self.paths)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_frontmatter_roundtrip(self):
        meta = {
            "account_id": "demo-acc",
            "name": "示例: 公众号",
            "content_modes": ["tietu", "article"],
            "shifts": {"morning": {"label": "早班 08:00", "batch_size": 2}},
            "tietu": {"title_max_len": 20, "require_hashtags": False},
        }
        md = dump_frontmatter(meta, "# Body\nHello")
        parsed, body = parse_frontmatter(md)
        self.assertEqual(parsed["account_id"], "demo-acc")
        self.assertEqual(parsed["name"], "示例: 公众号")
        self.assertEqual(parsed["content_modes"], ["tietu", "article"])
        self.assertEqual(parsed["shifts"]["morning"]["batch_size"], 2)
        self.assertFalse(parsed["tietu"]["require_hashtags"])
        self.assertIn("# Body", body)

    def test_cold_start_zero_accounts(self):
        self.assertEqual(self.store.status(), "unconfigured")
        self.assertEqual(self.store.list_accounts(), [])
        ok, errs, _ = self.store.validate_all(allow_empty=True)
        self.assertTrue(ok)
        self.assertEqual(errs, [])

        disp = MCPDispatcher(paths=self.paths)
        init_res = disp.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertIn("0 账号冷启动", init_res["result"]["instructions"])

        list_res = disp.handle_rpc(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_accounts", "arguments": {}}}
        )
        payload = json.loads(list_res["result"]["content"][0]["text"])
        self.assertEqual(payload["status"], "unconfigured")
        self.assertEqual(payload["accounts"], [])

    def test_account_id_validation_and_cross_account_lock(self):
        with self.assertRaises(ValueError):
            validate_account_id("../evil")
        with self.assertRaises(ValueError):
            validate_account_id("Upper_Case")

        self.store.upsert_account_config({"account_id": "acct-a", "name": "账号A", "preset": "tech-indie"})
        self.store.upsert_account_config({"account_id": "acct-b", "name": "账号B", "preset": "lifestyle-travel"})
        self.assertEqual(self.store.resolve_account(bound_account="acct-a"), "acct-a")
        with self.assertRaises(ValueError):
            self.store.resolve_account(account_id="acct-b", bound_account="acct-a")

    def test_three_layer_rule_inheritance(self):
        self.store.upsert_account_config(
            {"account_id": "acct-a", "name": "账号A", "preset": "tech-indie", "deai_skills": ["shuorenhua"]}
        )
        self.store.upsert_account_config(
            {"account_id": "acct-b", "name": "账号B", "preset": "general"}
        )
        # Layer 2 global override
        ov_dir = os.path.join(self.paths.shared_overrides_dir, "skills")
        os.makedirs(ov_dir, exist_ok=True)
        with open(os.path.join(ov_dir, "tietu_base.md"), "w", encoding="utf-8") as f:
            f.write("# GLOBAL OVERRIDE SENTINEL\n")

        # Layer 3 per-account override on acct-a only
        self.store.write_account_file("acct-a", "style_overrides.md", "## 封面风格覆写\n\n- 极简胶片风\n")

        eff_a = self.store.get_effective_rules("acct-a", "tietu_base")
        eff_b = self.store.get_effective_rules("acct-b", "tietu_base")
        self.assertIn("GLOBAL OVERRIDE SENTINEL", eff_a)
        self.assertIn("极简胶片风", eff_a)
        self.assertIn("GLOBAL OVERRIDE SENTINEL", eff_b)
        self.assertNotIn("极简胶片风", eff_b)

        deai_a = self.store.read_deai_skills(self.store.get_account_meta("acct-a")["deai_skills"])
        self.assertIn("shuorenhua.md", deai_a)
        self.assertNotIn("humanizer-zh.md", deai_a)

    def test_upsert_preserves_existing_logs(self):
        self.store.upsert_account_config({"account_id": "acct-a", "name": "账号A"})
        self.store.append_account_log("acct-a", "daily_log.md", "UNIQUE_LOG_ENTRY_12345")
        self.store.upsert_account_config({"account_id": "acct-a", "name": "账号A-改名", "description": "新简介"})
        log = self.store.read_account_file("acct-a", os.path.join("logs", "daily_log.md"))
        self.assertIn("UNIQUE_LOG_ENTRY_12345", log)
        meta = self.store.get_account_meta("acct-a")
        self.assertEqual(meta["name"], "账号A-改名")
        _, errs = validate_account_dir(self.store.account_dir("acct-a"), "acct-a")
        self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
