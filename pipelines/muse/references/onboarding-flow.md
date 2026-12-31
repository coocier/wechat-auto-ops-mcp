# Muse 模板建档流程

默认使用声明式配置文件建档（随时可中断保存，不丢输入）：

1. 在 Muse 云主机运行 `wechat-ops init`，生成：
   - `~/.wechat-ops-mcp/wechat-ops.yaml`（脱敏配置模板，不含密钥）
   - `~/.wechat-ops-mcp/secrets/mcp_accounts.json`（`0600` 权限占位密钥模板）
2. 参照 `pipelines/muse/wechat-ops.muse.yaml` 填写：
   - `global.delivery_mode: ssh_bridge`（无固定 IP 服务器则选 `local_export` 或 `direct` + `wechat_proxy_url`）
   - `global.ssh_bridge.{host,user,port,key_path}`
   - 每个账号的 `account_id`、`name`、`preset`（`tech-indie` / `lifestyle-travel` / `general`）、`content_modes`、`schedule_mode`、`image_policy: host_native`
3. 微信密钥**只在固定 IP 云服务器**通过 `wechat-ops set-secret --account <account_id>` 录入，绝不放进 Muse 云主机，也绝不发进聊天框。
4. 填完后执行 `wechat-ops apply --offline`（完成校验、建档并跑 `doctor` 检查）。
5. 挂载 `wechat-ops serve --stdio --account <account_id>` 后调用 `get_status` 和 `check_wechat` 验证。

如果用户明确希望在对话里一起起草配置，再收集定位、目标读者、不写的话题、内容形态、节奏和信源，调用 `upsert_account_config` 落盘，最后提醒用户去固定 IP 服务器配置 `set-secret` 与 SSH 公钥。
