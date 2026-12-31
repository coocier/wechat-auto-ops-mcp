---
name: wechat-auto-ops-muse
description: >-
  面向 Muse 云主机的多公众号运营技能（搭配 wechat-auto-ops-mcp 核心 stdio 服务与 ssh_bridge）。
  支持模板建档、日常选题写稿配图推草稿、规则纠偏固化、Diff 学习与一键回滚。
  绝对红线：只建草稿绝不发表，绝不删除草稿；绝不在对话中索取 AppSecret 或 API Key。
---

# Muse 多公众号运营技能

## 入口路由（先调 `onboarding_status`）

1. **`status == "unconfigured"`（0 账号冷启动）** → 先读 [references/onboarding-flow.md](references/onboarding-flow.md)，引导用户运行 `wechat-ops init`，按 `wechat-ops.muse.yaml` 填写 `delivery_mode: ssh_bridge` 并执行 `wechat-ops apply --offline`。如用户希望在对话中一起起草配置，再调用 `list_domain_presets` 与 `upsert_account_config`。
2. **日常运营 / 定时排班推草稿**：
   - 确认目标 `account_id`（会话启动时带了 `--account <id>` 可省略）。
   - 依次调用 `get_effective_rules`（以单号 `profile.md` 和 `style_overrides.md` 为最高优先级）、`get_operations_manual`、`get_source_rules`、`get_daily_log`、`get_analysis_log`、`get_topic_pool`。
   - 防重复核对 → 三段复盘 → 选题筛选 → 写稿与去 AI 味（按账号 `deai_skills`）→ 使用 Muse 内置生图并将**云主机本地磁盘路径**传给 `push_wechat_tietu` / `push_wechat_article` → 核对返回 `media_id`（或 `outbox job_id`）→ 追加日志并中文汇报。
3. **用户对文案或封面不满意** → 先读 [references/rule-iteration.md](references/rule-iteration.md)，使用 `apply_rule_update`、`learn_from_edit`、`rollback_rule_update` 或 `audit_rules`。
4. **遇微信 `40164` 白名单拦截** → 稿件已自动暂存 `outbox/`，告知用户报错中的精确出口 IP；加白后提示用户在固定 IP 服务器检查白名单并运行 `wechat-ops flush` 补推（或调用 `retry_outbox`）。

## 绝对红线

- 只建草稿（`newspic` / `news`）或导出本地成品包，**绝不自动发表、绝不删除草稿**。
- **绝不在对话中索取或回显** `AppSecret`、`access_token` 或生图 API Key；`ssh_bridge` 模式下微信密钥只存在于用户的固定 IP 服务器上。
- 推送结果不确定时禁止盲目重试，先用 `list_wechat_drafts` 或 `list_outbox` 只读核实。
