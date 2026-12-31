# 配置模板、出口档位与规则继承

本页是 [templates/wechat-ops.example.yaml](../templates/wechat-ops.example.yaml) 的字段参考手册，包含部署档位选型、数据目录结构以及三层规则继承与回滚机制。

## L0 到 L3 部署档位选型

| 档位 | 适用人群 | 怎么处理微信 IP 白名单 (`40164`) | 必填附加字段 |
| --- | --- | --- | --- |
| `L0_local_export` | 没服务器，不想配 `AppSecret` | 跳过微信接口，导出成品包和 30 秒核对卡到 `outbox/`，手动贴进后台 | 无 |
| `L1_local_direct` | 没服务器，用家里或办公电脑 | 直连微信；宽带 IP 变化撞 `40164` 自动暂存 `outbox/`，加白后运行 `wechat-ops flush` 补推 | 无 |
| `L2_proxy` | 没服务器，不想隔几天改白名单 | 走一条固定 IP 静态出口代理 | `global.wechat_proxy_url` |
| `L3_ssh_bridge` | 有固定 IP 服务器，用 Muse 云主机 | 凭证只放服务器，Muse 经 SSH 管道调用 `wechat-ops remote-push` | `global.ssh_bridge.host` |
| `L3_cloud_direct` | 有固定 IP 服务器，用纯云端沙盒 | 服务器直连微信并提供 HTTPS MCP | `global.base_url` |
| `L3_relay` | 有固定 IP 服务器，主要用本地电脑 | 挂载 `deploy/nginx-wx-relay.conf.sample`（20 行无状态反代，`access_log off`） | `global.wechat_api_base` |

## 配置文件顶层结构

`wechat-ops.yaml` 支持 `.yaml` / `.yml` 与 `.json` 两种格式，顶层包含 `global` 和 `accounts`。

### `global` 常用字段

| 字段 | 候选项 | 说明 |
| --- | --- | --- |
| `infra_tier` | `L0_local_export` / `L1_local_direct` / `L2_proxy` / `L3_ssh_bridge` / `L3_cloud_direct` / `L3_relay` | 出口档位，默认 `L0_local_export` |
| `host_archetypes` | `local_agent` / `muse` / `computer_use` / `gemini` / `cloud_remote` | 目标宿主数组（可多选），决定生成哪些客户端配置和提示词 |
| `base_url` | HTTPS URL | 远程 MCP 对外地址，仅 `L3_cloud_direct` / `gemini` / `cloud_remote` 需要 |
| `wechat_api_base` | URL | 微信 API 地址，默认 `https://api.weixin.qq.com`；`L3_relay` 填中转域名 |
| `wechat_proxy_url` | 代理 URL | `L2_proxy` 必填，如 `http://user:pass@ip:port` |
| `ssh_bridge` | 对象 | `host` / `user` / `port` / `key_path` / `remote_cmd` / `remote_home` |
| `image_gen` | 对象 | `enabled`、`default_provider`、`providers.<alias>.{type,base_url,model}`；`type` 可选 `openai_compat` 或 `gemini` |

禁止在 `wechat-ops.yaml` 中写入 `secret`、`appsecret`、`api_key`、`relay_token` 或 `password`。`wechat-ops apply` 会扫描并硬拦截这些键名。

### `accounts` 常用字段

| 字段 | 必填 | 候选项 / 约束 |
| --- | --- | --- |
| `account_id` | 是 | 小写英文/数字/`-`/`_`，1 到 64 位，不可重复 |
| `name` | 是 | 公众号显示名称 |
| `preset` | 是 | `tech-indie` / `lifestyle-travel` / `general` |
| `description` / `audience` / `persona` / `forbidden_topics` | 否 | 留空或省略时自动继承 `preset` 默认值 |
| `content_modes` | 是 | 非空数组，元素为 `tietu`、`article` |
| `default_mode` | 否 | 必须包含在 `content_modes` 中 |
| `schedule_mode` | 是 | `shifts` / `weekly` / `adhoc` |
| `shifts` | 否 | 仅 `shifts` 模式生效，省略默认 `morning` 和 `evening` |
| `image_policy` | 是 | `local_file` / `host_native` / `server_generate` / `manual_photo` |
| `deai_skills` | 否 | `humanizer-zh` / `shuorenhua` / `de-ai-writing` / `humanizer-chinese` |
| `focus_regions` / `collections` | 否 | 字符串数组，如 `[成都, 川西]` |
| `freshness_days` | 否 | 正整数，信源新鲜度窗口（天） |
| `tietu` | 否 | `title_max_len` (<=32), `content_min_len`, `content_max_len`, `min_paragraphs`, `require_hashtags`, `max_images` (<=20) |
| `article` | 否 | `title_max_len` (<=64), `digest_max_len` (<=120), `max_images` (<=20) |
| `sources` | 否 | 自定义信源数组（字符串或 `{category,name,url,signal,freshness,note}` 对象）；省略则继承预设信源 |

## 数据目录与升级隔离

所有可变数据默认放在 `~/.wechat-ops-mcp/`，与代码仓库物理分离。执行 `git pull` 或升级包版本不会覆盖你的配置、密钥和历史日志：

```text
~/.wechat-ops-mcp/
  wechat-ops.yaml             # 你的声明式主配置（不含密钥）
  config.json                 # apply 编译出的运行时全局配置
  secrets/mcp_accounts.json   # 0600 权限，微信 AppID/AppSecret 与生图 API Key
  ops/
    shared/overrides/         # 第 2 层：用户全局覆写（同名文件覆盖内置默认）
    accounts/<account_id>/    # 第 3 层：profile.md、style_overrides.md、manual.md、sources.md、logs/、.history/
  outbox/                     # L0 成品包与 L1 40164 暂存发件箱
  tmp_assets/                 # asset:// 临时图（默认 TTL 24 小时）
  workflows/                  # 自动编译的客户端配置、锁死端点、提示词与定时脚本
  state/                      # OAuth token 与授权口令
```

## 三层规则继承与生产锁

规则优先级从低到高：
1. **内置默认层**（`src/wechat_ops_mcp/assets/shared/`）：贴图封面铁律、事实七锚、标题留缺口、6 步润色、四道去 AI 味规范、长图文规范与 `ops_methodology.md`。
2. **用户全局覆写层**（`~/.wechat-ops-mcp/ops/shared/overrides/`）：同名文件覆写内置规范，影响所有账号。
3. **单号专属层**（`profile.md` 硬参数 + `style_overrides.md` 四个固定槽位：封面风格、标题偏好、正文语气、最多 3 组正反对比范例）：冲突时以此层为准。

重复运行 `wechat-ops apply` 是幂等的，不会覆盖 `logs/` 与你已定制的 `style_overrides.md`。

生产环境稳定后，可设置环境变量 `MCP_READONLY_CONFIG=1`，锁定 `upsert_account_config`、`apply_rule_update`、`learn_from_edit(apply=True)`、`rollback_rule_update` 和 `compile_automation_workflows`，防止定时任务误改规则。
