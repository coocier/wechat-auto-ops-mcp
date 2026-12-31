# 5 步渐进式交互建档指南

每次只问 **1~2 个问题**，用合理默认值兜底，避免一次甩出冗长表单：

1. **全局与运行环境**：管理几个号？主要在哪个平台跑（Muse / Gemini 定时任务 / 本地 Agent）？手头有无固定 IP 云服务器（决定 L0–L3 档位）？
2. **逐号身份与红线**：公众号显示名、一句话简介、目标读者、明确不写的话题，推荐一个内置预设包（`tech-indie` / `lifestyle-travel` / `general`），自动生成 `account_id` 供确认。
3. **形态、人设与配图**：发贴图 / 长图文 / 两者兼有？语气人设？配图策略（`host_native` / `server_generate` / `local_file` / `manual_photo`）？
4. **信源与 2~3 条样例确认**：保留预设推荐信源、贴自定义信源还是混合？如含地域侧重可填 `focus_regions`。给出 2~3 个模拟选题方向让用户点赞/否决以校准边界。
5. **排班与安全收尾**：固定班次（`shifts`）/ 周更（`weekly`）/ 按需（`adhoc`）？有无固定合集？收齐后调用 `upsert_account_config` 与 `compile_automation_workflows`；**最后引导用户在本地终端运行 `wechat-ops setup` 或访问带口令的 `/setup/secrets` 安全录入凭证**，再调 `check_wechat` 验证联通。
