import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from wechat_ops_mcp.config_template import (
    ConfigValidationError,
    apply_config_file,
    init_config_workspace,
    load_config_file,
    parse_yaml_document,
    validate_config_doc,
)
from wechat_ops_mcp.paths import BUILTIN_TEMPLATES_DIR, WorkspacePaths
from wechat_ops_mcp.wechat_client import WeChatClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
ROOT_TEMPLATES_DIR = os.path.join(ROOT_DIR, "templates")


class TestConfigTemplate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wxops_tpl_")
        self.paths = WorkspacePaths(home_dir=self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run_cli(self, args, home_dir=None, stdin_text=None):
        env = dict(os.environ)
        env["PYTHONPATH"] = SRC_DIR
        env["WECHAT_OPS_HOME"] = home_dir or self.tmp
        return subprocess.run(
            [sys.executable, "-m", "wechat_ops_mcp"] + args,
            env=env,
            input=stdin_text,
            capture_output=True,
            text=True,
        )

    def test_root_and_package_templates_in_sync_and_valid(self):
        for fn in ("wechat-ops.example.yaml", "secrets.example.json"):
            root_path = os.path.join(ROOT_TEMPLATES_DIR, fn)
            pkg_path = os.path.join(BUILTIN_TEMPLATES_DIR, fn)
            self.assertTrue(os.path.isfile(root_path), root_path)
            self.assertTrue(os.path.isfile(pkg_path), pkg_path)
            with open(root_path, "rb") as rf, open(pkg_path, "rb") as pf:
                self.assertEqual(rf.read(), pf.read(), f"{fn} 根目录与包内模板不一致")

        doc = load_config_file(os.path.join(ROOT_TEMPLATES_DIR, "wechat-ops.example.yaml"))
        errors, warnings = validate_config_doc(doc)
        self.assertEqual(errors, [], f"官方示例模板应 0 错误：{errors}")
        self.assertEqual(warnings, [], f"官方示例模板应 0 警告：{warnings}")
        self.assertEqual(doc["global"]["infra_tier"], "L0_local_export")
        self.assertEqual(doc["accounts"][0]["account_id"], "my-tech-account")

    def test_yaml_parser_edge_cases(self):
        sample = """
# 顶部注释
global:
  infra_tier: L0_local_export # 行尾注释
  host_archetypes: [local_agent, muse]
  base_url: "https://example.com/a#b"
accounts:
  # 第一项前注释
  - account_id: acct-one
    name: "测试号 #1"
    preset: tech-indie
    shifts:
      morning:
        label: "上午班 08:00"
        batch_size: 2
    sources:
      - category: "核心源"
        name: "博客"
        url: "https://blog.example.com/rss.xml"
      - "https://plain.example.com/feed"
"""
        doc = parse_yaml_document(sample)
        self.assertEqual(doc["global"]["base_url"], "https://example.com/a#b")
        self.assertEqual(doc["accounts"][0]["name"], "测试号 #1")
        self.assertEqual(doc["accounts"][0]["shifts"]["morning"]["label"], "上午班 08:00")
        self.assertEqual(doc["accounts"][0]["sources"][0]["url"], "https://blog.example.com/rss.xml")
        self.assertEqual(doc["accounts"][0]["sources"][1], "https://plain.example.com/feed")

        with self.assertRaises(ValueError) as ctx_tab:
            parse_yaml_document("global:\n\tinfra_tier: L0_local_export\n")
        self.assertIn("第 2 行", str(ctx_tab.exception))
        self.assertIn("Tab", str(ctx_tab.exception))

        with self.assertRaises(ValueError) as ctx_bad:
            parse_yaml_document("global:\n  not_a_kv_pair\n")
        self.assertIn("第 2 行", str(ctx_bad.exception))

    def test_validation_catches_secrets_and_all_errors_in_one_pass(self):
        bad_doc = {
            "global": {
                "infra_tier": "L9_unknown",
                "host_archetypes": ["bogus_host"],
                "image_gen": {"enabled": True, "default_provider": "openai", "providers": {}},
                "api_key": "sk-should-be-blocked",
            },
            "accounts": [
                {
                    "account_id": "dup-id",
                    "name": "",
                    "preset": "no-such-preset",
                    "content_modes": ["invalid_mode"],
                    "image_policy": "bad_policy",
                    "secret": "wx-secret-leak",
                    "tietu": {"title_max_len": 99, "content_min_len": 500, "content_max_len": 100},
                },
                {
                    "account_id": "dup-id",
                    "name": "重复账号",
                    "preset": "general",
                },
            ],
        }
        errors, _ = validate_config_doc(bad_doc)
        joined = "\n".join(errors)
        self.assertIn("global.api_key", joined)
        self.assertIn("secret", joined)
        self.assertIn("global.infra_tier", joined)
        self.assertIn("global.host_archetypes", joined)
        self.assertIn("default_provider", joined)
        self.assertIn("account_id 重复", joined)
        self.assertIn("no-such-preset", joined)
        self.assertIn("invalid_mode", joined)
        self.assertIn("bad_policy", joined)
        self.assertIn("超过微信接口上限 32", joined)
        self.assertIn("content_min_len 不能大于 content_max_len", joined)

        # Tier-specific required fields
        tier_doc = {
            "global": {"infra_tier": "L2_proxy", "host_archetypes": ["local_agent"]},
            "accounts": [{"account_id": "demo", "name": "Demo", "preset": "general"}],
        }
        e_proxy, _ = validate_config_doc(tier_doc)
        self.assertTrue(any("wechat_proxy_url" in e for e in e_proxy))

        tier_doc["global"]["infra_tier"] = "L3_ssh_bridge"
        e_ssh, _ = validate_config_doc(tier_doc)
        self.assertTrue(any("ssh_bridge.host" in e for e in e_ssh))

    def test_init_apply_dry_run_idempotency_and_opencode_output(self):
        init_res = init_config_workspace(self.paths)
        self.assertEqual(init_res["config_action"], "created")
        self.assertEqual(init_res["secrets_action"], "created")
        self.assertEqual(stat.S_IMODE(os.stat(self.paths.secrets_file).st_mode), 0o600)

        # Second init preserves both files
        init_res2 = init_config_workspace(self.paths)
        self.assertEqual(init_res2["config_action"], "exists")
        self.assertEqual(init_res2["secrets_action"], "exists")

        # Write sentinel to secrets, verify --force on init still never overwrites secrets
        with open(self.paths.secrets_file, "w", encoding="utf-8") as f:
            json.dump({"accounts": {"keep": {"appid": "wx123", "secret": "s123"}}, "image_providers": {}}, f)
        init_res3 = init_config_workspace(self.paths, force=True)
        self.assertEqual(init_res3["config_action"], "overwritten")
        self.assertEqual(init_res3["secrets_action"], "exists")
        self.assertIn("keep", json.load(open(self.paths.secrets_file, encoding="utf-8"))["accounts"])

        # dry-run writes nothing
        dry = apply_config_file(init_res["config_path"], self.paths, dry_run=True, offline=True)
        self.assertTrue(dry["dry_run"])
        self.assertFalse(os.path.isfile(self.paths.config_file))
        self.assertFalse(os.path.isdir(os.path.join(self.paths.accounts_dir, "my-tech-account")))

        # apply --offline creates account, compiles opencode-mcp.json, passes doctor
        r_apply = self._run_cli(["apply", "--offline"])
        self.assertEqual(r_apply.returncode, 0, r_apply.stderr + r_apply.stdout)
        self.assertIn("结论：检查通过", r_apply.stdout)

        opencode_path = os.path.join(self.paths.workflows_dir, "clients", "opencode-mcp.json")
        self.assertTrue(os.path.isfile(opencode_path))
        oc = json.load(open(opencode_path, encoding="utf-8"))
        self.assertEqual(oc["mcp"]["wechat-ops-my-tech-account"]["type"], "local")
        self.assertIsInstance(oc["mcp"]["wechat-ops-my-tech-account"]["command"], list)
        self.assertIn("WECHAT_OPS_HOME", oc["mcp"]["wechat-ops-my-tech-account"]["environment"])

        # Re-apply preserves logs and style_overrides
        daily_log = os.path.join(self.paths.accounts_dir, "my-tech-account", "logs", "daily_log.md")
        with open(daily_log, "a", encoding="utf-8") as f:
            f.write("\nKEEP_THIS_LOG_LINE\n")
        ov_path = os.path.join(self.paths.accounts_dir, "my-tech-account", "style_overrides.md")
        with open(ov_path, "a", encoding="utf-8") as f:
            f.write("\nKEEP_THIS_STYLE_LINE\n")

        r_reapply = self._run_cli(["apply", "--offline"])
        self.assertEqual(r_reapply.returncode, 0, r_reapply.stderr + r_reapply.stdout)
        self.assertIn("KEEP_THIS_LOG_LINE", open(daily_log, encoding="utf-8").read())
        self.assertIn("KEEP_THIS_STYLE_LINE", open(ov_path, encoding="utf-8").read())

    def test_placeholder_secret_rejected_and_set_secret_works(self):
        self._run_cli(["init"])
        wx = WeChatClient(paths=self.paths)
        with self.assertRaises(RuntimeError) as ctx:
            wx.load_account_credentials("my-tech-account")
        self.assertIn("占位凭证", str(ctx.exception))

        r_set = self._run_cli(
            ["set-secret", "--account", "my-tech-account", "--appid", "wx987654321", "--secret-stdin"],
            stdin_text="real_secret_value_abc\n",
        )
        self.assertEqual(r_set.returncode, 0, r_set.stderr + r_set.stdout)
        self.assertNotIn("real_secret_value_abc", r_set.stdout)
        self.assertEqual(stat.S_IMODE(os.stat(self.paths.secrets_file).st_mode), 0o600)
        creds = wx.load_account_credentials("my-tech-account")
        self.assertEqual(creds["appid"], "wx987654321")
        self.assertEqual(creds["secret"], "real_secret_value_abc")

    def test_setup_alias_is_non_interactive(self):
        home2 = os.path.join(self.tmp, "setup_home")
        r_setup = self._run_cli(["setup"], home_dir=home2, stdin_text="")
        self.assertEqual(r_setup.returncode, 0, r_setup.stderr + r_setup.stdout)
        self.assertIn("脱敏配置模板", r_setup.stdout)
        self.assertTrue(os.path.isfile(os.path.join(home2, "wechat-ops.yaml")))

    def test_docs_links_and_no_em_dash(self):
        md_files = [os.path.join(ROOT_DIR, "README.md")]
        docs_dir = os.path.join(ROOT_DIR, "docs")
        for dirpath, _, filenames in os.walk(docs_dir):
            for fn in filenames:
                if fn.endswith(".md"):
                    md_files.append(os.path.join(dirpath, fn))

        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        for path in md_files:
            with open(path, encoding="utf-8") as mf:
                content = mf.read()
            self.assertNotIn("—", content, f"{path} 包含破折号 —")
            for target in link_re.findall(content):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                target_clean = target.split("#", 1)[0]
                resolved = os.path.normpath(os.path.join(os.path.dirname(path), target_clean))
                self.assertTrue(
                    os.path.exists(resolved),
                    f"{path} 存在死链：{target} -> {resolved}",
                )


if __name__ == "__main__":
    unittest.main()
