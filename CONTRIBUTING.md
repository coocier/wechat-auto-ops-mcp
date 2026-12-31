# Contributing

感谢参与 `wechat-auto-ops-mcp`！提交 PR 前请确认：

## 基本原则
1. **保持核心零第三方依赖**：`src/wechat_ops_mcp/` 仅使用 Python 3.9+ 标准库。
2. **严守草稿箱红线**：绝不添加自动发表或删除草稿接口。
3. **严守隐私红线**：PR、示例、测试与预设包中禁止包含任何真实域名、个人公众号名、`AppID`、`AppSecret`、API Key 或私人历史日志。
4. **验证**：本地运行全部测试并通过：
   ```bash
   PYTHONPATH=src python3 -m unittest discover -s tests -v
   ```

## 提交前检查清单
- [ ] 新增或修改的行为有对应单元测试
- [ ] 未引入第三方强制依赖
- [ ] 未提交任何 `secrets/`、`mcp_accounts.json`、`password.txt` 或真实域名
- [ ] 如新增预设包（`assets/presets/`），使用中性可复用的描述与公开可核实的信源
