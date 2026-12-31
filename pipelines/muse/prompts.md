# Muse 常用提示词

直接复制对应场景发给 Muse。

## 1. 首次拉取安装与配置检查

```text
请拉取 <YOUR_GITHUB_REPO_URL> 并执行 `pip install -e .`。
先运行 `wechat-ops init` 生成 `~/.wechat-ops-mcp/wechat-ops.yaml`，我会参照 `pipelines/muse/wechat-ops.muse.yaml` 填好固定 IP 服务器的 SSH 连接信息，再让你运行 `wechat-ops apply --offline`。
硬约束：绝不要向我索取微信 AppSecret 或 API Key，密钥我只会放在固定 IP 服务器本地。完成后跑 `wechat-ops doctor --offline --rules` 并把真实输出贴给我。
```

## 2. 日常 / 定时排班推草稿

```text
为公众号 `<account_id>` 执行本班次草稿生产（只建草稿，绝不发表，绝不删除草稿）。
1. 先调用 `get_effective_rules`、`get_operations_manual`、`get_source_rules`、`get_daily_log`、`get_analysis_log` 和 `get_topic_pool`，确认防重复。
2. 结合最新日志快照做简短复盘（无快照写明「尚无快照」，禁止编造数字）。
3. 按信源门槛选题、写稿、过账号启用的去 AI 味规范与事实核对。
4. 用你内置生图能力生成配图，直接把云主机本地磁盘路径传给 `push_wechat_tietu` 或 `push_wechat_article`（不要转成 Base64）。
5. 核对返回的公众号名称、`account_id` 和 `media_id`（或 `outbox job_id`），调用 `append_daily_log` 等工具留痕，最后用中文汇报产出清单与待我手动事项（审稿、标签标蓝、合集、AI 声明、发表）。
```

## 3. 内容或封面不满意，固化成长期规则

```text
刚才这篇内容我对以下地方不满意：<写下具体问题，例如「封面不要放巨型数字」「正文太像通稿」>。
判断哪些该前移为 `profile.md` 硬参数，哪些该直接替换 `style_overrides.md` 对应槽位（不要在文末堆补丁）。
如果我附带了 AI 初稿和我改好的终稿，先调用 `learn_from_edit(apply=False)` 给我看提取到的 1 到 3 条差异；等我确认后再落盘，并贴出 `snapshot_id` 和 `audit_rules` 输出。
```

## 4. 改完规则变差，一键回滚

```text
调用 `list_rule_history` 列出公众号 `<account_id>` 最近的快照 ID 和修改时间。等我选定版本后调用 `rollback_rule_update` 恢复，再重新调用 `get_effective_rules` 贴出确认结果。
```
