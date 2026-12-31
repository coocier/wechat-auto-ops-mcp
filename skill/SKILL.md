---
name: wechat-auto-ops-mcp
description: >-
  开源通用多公众号运营与草稿箱发布 MCP 技能。支持：
  (1) 0 账号冷启动时的模板优先建档（`wechat-ops init` -> `wechat-ops apply`）与自动化流编译；
  (2) 按三层规则继承执行日常选题、写稿、配图、草稿推送（或 L0 成品包导出 / L1 Outbox 补推）；
  (3) 后期纠偏固化、Diff 学习、规则审计与一键回滚。
  核心红线：只建草稿，绝不发表，绝不删除草稿；绝不在聊天中索取 AppSecret 或 API Key。
---

# 多公众号通用运营技能（wechat-auto-ops-mcp）

## 入口路由（先调 `onboarding_status`）

1. **`status == "unconfigured"`（0 账号冷启动）** → 进入 **建档模式**：先读 `references/onboarding-flow.md`，优先引导用户运行 `wechat-ops init` 生成脱敏模板 `wechat-ops.yaml` 离线填妥后执行 `wechat-ops apply`；如用户希望在对话里一起起草配置，再帮用户整理并调用 `upsert_account_config` 与 `compile_automation_workflows`。
2. **执行日常运营/推草稿** → 进入 **运营模式**：
   - 确认目标 `account_id`（锁死端点 `/mcp/<account_id>` 可免传）。
   - 调用 `get_effective_rules`（三层合并视图，以单号 `profile.md` / `style_overrides.md` 为最高优先级）、`get_operations_manual`、`get_source_rules`、`get_daily_log`、`get_analysis_log`、`get_topic_pool`。
   - 防重复核对 → 三段复盘 → 选题三条门槛筛选 → 写稿与去 AI 味（按账号 `deai_skills`）→ 按 `image_policy` 准备图片（参考 `references/host-archetypes.md`）→ 调用 `push_wechat_tietu` / `push_wechat_article` → 追加日志并汇报。
3. **用户对生成内容或封面不满意** → 进入 **规则迭代模式**：先读 `references/rule-iteration.md`，使用 `apply_rule_update`、`learn_from_edit`、`rollback_rule_update` 或 `audit_rules`。
4. **遇微信 `40164` 白名单拦截** → 稿件已自动暂存 `Outbox`，告知用户精确出口 IP；加白后调用 `retry_outbox`（或 `wechat-ops flush`）幂等补推。

## 绝对红线

- 只建草稿（`newspic`/`news`）或导出本地成品包，**绝不自动发表、绝不删除草稿**。
- **绝不在对话中索取或回显** `AppSecret`、`access_token` 或生图 API Key。
- 推送结果不确定时禁止盲目重试，先用 `list_wechat_drafts` 或 `list_outbox` 只读核实。
