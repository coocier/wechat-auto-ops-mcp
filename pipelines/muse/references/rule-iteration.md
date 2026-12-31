# 规则迭代、Diff 学习与一键回滚

1. **硬参数左移（`profile_params`）**：字数上限、最小段数、是否强制 `#标签`、去 AI 味规范清单、配图策略等，直接用 `apply_rule_update(target="profile_params", ...)` 写入 `profile.md`，热生效并经过强校验。
2. **软品味槽位覆写（`style_overrides`）**：封面风格、标题偏好、正文语气使用 `apply_rule_update(target="style_overrides", updates={"封面风格覆写": "..."})` **直接替换对应槽位**，不在文末堆补丁。
3. **单次 vs 长期**：先确认用户是要改这一篇还是以后都这么改；同类反馈出现 2 次及以上再主动建议固化。
4. **从用户终稿学习（`learn_from_edit`）**：先设 `apply=False` 展示提炼出的差异规则和预览；用户确认后再设 `apply=True` 落盘，系统自动最多保留 3 组范例（淘汰最早一组）。
5. **留痕与回滚**：每次修改自动快照到 `.history/` 并写入 `logs/rule_changelog.tsv`。效果变差时调用 `rollback_rule_update` 无损恢复。
6. **定期体检**：调用 `audit_rules`（或运行 `wechat-ops doctor --rules`）检查体积（>4KB）、条数（>25）与重复项。
