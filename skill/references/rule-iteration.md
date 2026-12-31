# 后期规则优化、Diff 学习与一键回滚

1. **硬参数左移（`profile_params`）**：字数上限、最小段数、是否强制 `#标签`、启用哪几道去 AI 味规范、配图策略等，直接用 `apply_rule_update(target="profile_params", ...)` 修改 `profile.md`，热生效且经 Schema 强校验。
2. **软品味槽位覆写（`style_overrides`）**：封面风格、标题偏好、正文语气使用 `apply_rule_update(target="style_overrides", updates={"封面风格覆写": "..."})` **直接替换槽位**，不在文末堆补丁。
3. **单次 vs 长期**：先确认用户是只改本篇还是长期规则；同类吐槽出现 ≥2 次时主动建议固化。
4. **从用户终稿学习（`learn_from_edit`）**：先以 `apply=False` 展示提取的差异规则与对比预览；用户确认后再设 `apply=True` 落盘，系统自动限制最多保留 3 组范例（FIFO 淘汰）。
5. **留痕与一键回滚**：每次写入自动快照到 `.history/` 并记入 `logs/rule_changelog.tsv`。效果变差时调用 `rollback_rule_update` 即可无损退回。
6. **定期除草**：调用 `audit_rules`（或 `wechat-ops doctor --rules`）检查体积（>4KB）、条目数（>25）与重复项。
