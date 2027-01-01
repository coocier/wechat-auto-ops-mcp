---
name: wechat-auto-ops
description: Multi-account WeChat Official Account draft-only operations workflow using the wechat-auto-ops MCP server. Use for onboarding accounts, drafting newspic/news posts, de-AI-ifying copy, checking Outbox 40164 recovery, and iterating account style rules.
---

# WeChat Auto Ops (Draft-Only)

## Entry Routing

1. Start every workflow by calling `onboarding_status` to check configured accounts, credentials, and `delivery_mode`.
2. **Cold start (`status == "unconfigured"`)**:
   - Call `list_domain_presets` and help draft an account via `upsert_account_config`, or guide the user to run `uvx wechat-auto-ops-mcp init` and `uvx wechat-auto-ops-mcp apply --offline`.
3. **Daily draft creation**:
   - Confirm target `account_id` via `list_accounts`.
   - Read `get_effective_rules`, `get_operations_manual`, `get_source_rules`, and `get_daily_log` (plus `get_analysis_log` / `get_topic_pool` as needed).
   - Check duplicates, draft and apply account `deai_skills`, pass images as local disk paths or `asset://` handles when possible, push via `push_wechat_tietu` or `push_wechat_article`, then log the outcome via `append_daily_log`.
4. **Rule iteration / feedback**:
   - Use `apply_rule_update`, `learn_from_edit`, `list_rule_history`, `rollback_rule_update`, or `audit_rules`.
5. **WeChat `40164` IP whitelist error**:
   - The draft is safely queued in `outbox/`. Report the exact rejected IP from the error; after whitelisting, retry with `retry_outbox` (or `wechat-ops flush`).

## Hard Safety Red Lines

- Drafts ONLY (`newspic` / `news`) or local `outbox/` export bundles. NEVER publish or delete drafts.
- NEVER ask for, accept, or echo WeChat `AppSecret`, `access_token`, or image API keys in chat. Credentials live strictly in the local `0600` file managed by `uvx wechat-auto-ops-mcp set-secret --account <account_id>` (or on a fixed-IP SSH bridge host).
- When push outcome is uncertain, read `list_wechat_drafts` or `list_outbox` first instead of retrying blindly.
