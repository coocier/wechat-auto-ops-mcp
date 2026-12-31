# 常用运营提示词

直接复制对应场景的提示词发给已挂载 `wechat-auto-ops-mcp` 的 AI 助手。

## 1. 让 AI 帮你起草 `wechat-ops.yaml`

```text
请先看本仓库的 `templates/wechat-ops.example.yaml`。我想运营 <数量> 个公众号：<简单描述定位、目标读者、平时看什么信源、在哪个平台跑、有没有固定 IP 服务器>。
帮我生成一份完整的 `wechat-ops.yaml`（不要放任何密钥），然后运行 `wechat-ops apply <文件路径> --dry-run` 把真实校验输出贴给我。
```

## 2. 执行一轮选题与推草稿

```text
为公众号 `<account_id>` 执行一轮草稿生产（只建草稿，绝不发表，绝不删除草稿）。
先调用 `get_effective_rules`、`get_operations_manual`、`get_source_rules`、`get_daily_log`、`get_analysis_log` 和 `get_topic_pool` 确认防重复，再按该号 `image_policy` 准备配图并推送。
完成后核对返回的公众号名称、`account_id`、`media_id`（或 L0 的 `job_id`），追加写入 `daily_log`，贴出产出清单和待我确认事项（标签标蓝、合集、AI 声明、发表）。
```

## 3. 对文案或封面不满意，固化为长期规则

```text
刚才这篇内容我对以下地方不满意：<写下具体问题，例如「封面不要放巨型数字」「语气太像通稿」>。
判断哪些该前移为 `profile.md` 硬参数，哪些该写入 `style_overrides.md` 对应槽位（别在文末堆补丁）。
如果我贴出了「AI 初稿」和「我改好的终稿」，先调 `learn_from_edit(apply=False)` 列出提取到的 1 到 3 条差异给我确认；确认后再落盘，并贴出 `snapshot_id` 和 `audit_rules` 结果。
```

## 4. 改完规则发现效果变差，一键回滚

```text
调用 `list_rule_history` 列出公众号 `<account_id>` 最近的规则改动时间和快照 ID。等我选定要退回的版本后，调用 `rollback_rule_update` 恢复，再重新调用 `get_effective_rules` 贴出确认结果。
```
