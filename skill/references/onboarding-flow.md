# 模板优先建档指南

默认推荐**声明式配置模板**建档（用户可随时中断去收集资料，不会因关闭终端而丢失输入）：

1. 引导用户运行 `wechat-ops init`，生成：
   - `~/.wechat-ops-mcp/wechat-ops.yaml`（脱敏配置模板，每个字段均标注是否必填与全部候选项）
   - `~/.wechat-ops-mcp/secrets/mcp_accounts.json`（`0600` 权限占位密钥模板）
2. 告诉用户按注释离线填写 `wechat-ops.yaml`，重点确定：
   - `global.infra_tier`（L0-L3 出口档位）与 `global.host_archetypes`（目标 AI 平台）
   - 每个账号的 `account_id`、`name`、`preset`（`tech-indie` / `lifestyle-travel` / `general`）、`content_modes`、`schedule_mode`、`image_policy`
3. 需要直推微信或使用服务端生图时，引导用户在终端执行 `wechat-ops set-secret --account <account_id>`（或访问带口令的 `/setup/secrets`），**绝不在对话中索取密钥**。
4. 填完后执行 `wechat-ops apply`（L0 或无外网加 `--offline`），校验通过后自动编译全部客户端配置并运行体检。

如果用户明确希望 AI 协助起草配置，再按以下精简顺序收集信息并写入 `wechat-ops.yaml` 或调用 `upsert_account_config`：
- 账号定位、目标读者、明确不写的话题与行业预设包
- 内容形态、发布节奏与配图通道
- 推荐信源是否保留或需补充自定义信源 / `focus_regions`
- 完成后调用 `compile_automation_workflows`，并提醒用户自行通过 `wechat-ops set-secret` 录入凭证。
