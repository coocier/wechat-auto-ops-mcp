import os
import re
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_PKG_DIR = os.path.join(ROOT_DIR, "src", "wechat_ops_mcp")

# Identifiers that must NEVER reappear inside the platform-agnostic core package.
FORBIDDEN_CORE_TOKENS = (
    "VALID_HOST_ARCHETYPES",
    "host_archetype",
    "computer_use",
    "cloud_remote",
    "opencode",
    "L0_local_export",
    "L1_local_direct",
    "L2_proxy",
    "L3_ssh_bridge",
    "L3_cloud_direct",
    "L3_relay",
    "gdrive://",
    "normalize_gdrive_url",
    "create_http_server",
    "compile_workflows",
    "workflow_compiler",
    "compile_automation_workflows",
    "workflow_targets",
)


class TestArchitectureBoundary(unittest.TestCase):
    def test_core_package_has_no_multi_platform_or_http_residue(self):
        self.assertFalse(
            os.path.exists(os.path.join(SRC_PKG_DIR, "workflow_compiler.py")),
            "workflow_compiler.py must remain deleted",
        )
        violations = []
        for dirpath, _, filenames in os.walk(SRC_PKG_DIR):
            for fn in sorted(filenames):
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(dirpath, fn)
                rel = os.path.relpath(path, ROOT_DIR)
                with open(path, encoding="utf-8") as f:
                    content = f.read()
                for token in FORBIDDEN_CORE_TOKENS:
                    if token in content:
                        violations.append(f"{rel}: found forbidden token {token!r}")
        self.assertEqual(violations, [], "Architecture boundary violations:\n" + "\n".join(violations))

    def test_core_package_has_no_bare_open_calls(self):
        bare_open_re = re.compile(r"(?<!with\s)(?<!\w)open\(")
        violations = []
        for dirpath, _, filenames in os.walk(SRC_PKG_DIR):
            for fn in sorted(filenames):
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(dirpath, fn)
                rel = os.path.relpath(path, ROOT_DIR)
                with open(path, encoding="utf-8") as f:
                    for lineno, line in enumerate(f, 1):
                        stripped = line.strip()
                        if stripped.startswith("#"):
                            continue
                        if bare_open_re.search(line) and "opener.open(" not in line:
                            violations.append(f"{rel}:{lineno}: {stripped}")
        self.assertEqual(violations, [], "Use `with open(...)` to avoid ResourceWarning:\n" + "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
