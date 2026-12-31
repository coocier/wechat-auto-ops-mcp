import hashlib
import os
import shutil
import tempfile
import unittest

from wechat_ops_mcp.account_store import AccountStore
from wechat_ops_mcp.paths import WorkspacePaths
from wechat_ops_mcp.rule_manager import RuleManager


class TestRuleIteration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_rules_")
        self.paths = WorkspacePaths(home_dir=self.tmp)
        self.store = AccountStore(paths=self.paths)
        self.store.upsert_account_config({"account_id": "demo", "name": "Demo 号"})
        self.rm = RuleManager(self.store)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _md5(self, rel):
        with open(os.path.join(self.store.account_dir("demo"), rel), "rb") as f:
            data = f.read()
        return hashlib.md5(data).hexdigest()

    def test_update_params_and_rollback_identity(self):
        orig_hash = self._md5("profile.md")
        res = self.rm.apply_rule_update(
            "demo",
            target="profile_params",
            updates={"tietu.require_hashtags": False, "deai_skills": ["shuorenhua"]},
            reason="测试关闭标签",
            verify_metric="同龄阅读",
        )
        self.assertFalse(self.store.get_account_meta("demo")["tietu"]["require_hashtags"])
        self.assertNotEqual(self._md5("profile.md"), orig_hash)

        # Rollback restores exact byte-for-byte file
        rb = self.rm.rollback("demo", snapshot_id=res["snapshot_id"])
        self.assertEqual(rb["restored_file"], "profile.md")
        self.assertEqual(self._md5("profile.md"), orig_hash)

        changelog = self.store.read_account_file("demo", os.path.join("logs", "rule_changelog.tsv"))
        self.assertIn("update_params", changelog)
        self.assertIn("rollback", changelog)

    def test_invalid_param_auto_rolls_back(self):
        orig_hash = self._md5("profile.md")
        with self.assertRaises(ValueError):
            self.rm.apply_rule_update("demo", target="profile_params", updates={"tietu.title_max_len": 99})
        self.assertEqual(self._md5("profile.md"), orig_hash)

    def test_learn_from_edit_max_3_examples(self):
        for i in range(1, 5):
            res = self.rm.learn_from_edit(
                "demo",
                ai_draft=f"值得注意的是，这是第{i}篇初稿！！！",
                user_final=f"这是第{i}篇终稿。",
                target="copy",
                apply=True,
            )
            self.assertTrue(res["applied"])
        md = self.store.read_account_file("demo", "style_overrides.md")
        self.assertEqual(md.count("### 范例 "), 3)
        self.assertNotIn("第1篇", md)
        self.assertIn("第4篇", md)

    def test_audit_rules_bloat_detection(self):
        healthy = self.rm.audit_rules("demo")
        self.assertTrue(healthy["healthy"])

        bloated = "## 正文语气覆写\n\n" + "\n".join(f"- 规则条目 {i}：请务必遵守很长的描述" for i in range(30)) + "\n" * 10
        bloated += "x" * 4500
        self.store.write_account_file("demo", "style_overrides.md", bloated)
        rep = self.rm.audit_rules("demo")
        self.assertFalse(rep["healthy"])
        self.assertTrue(any("体积偏大" in w for w in rep["warnings"]))
        self.assertTrue(any("条目过多" in w for w in rep["warnings"]))


if __name__ == "__main__":
    unittest.main()
