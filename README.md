# wechat-auto-ops-mcp

纯 Python 3.9+ 标准库实现（零第三方强制依赖）的多公众号运营与草稿箱 MCP 服务。用一份脱敏配置文件定义你的公众号、信源、排班和出口档位，再按你使用的 AI 平台挂载对应指南。

两条硬红线：
- 只建草稿（贴图 `newspic` / 长图文 `news`）或导出本地成品包，绝不自动发表，绝不删除草稿。
- 绝不把微信 `AppSecret` 或生图 API Key 写入配置文件模板或发进 AI 对话；密钥只放在 `0600` 权限的本地文件中。

## 开始前准备清单

先看一眼脱敏示例模板 [templates/wechat-ops.example.yaml](templates/wechat-ops.example.yaml) 和 [templates/secrets.example.json](templates/secrets.example.json)，提前备好下面几样东西（可以边查边填，随时保存）：

| 准备项 | 是否必填 | 说明 |
| --- | --- | --- |
| Python 3.9+（或 Docker） | 必填 | 运行 `wechat-ops` CLI 或启动容器 |
| 公众号基本信息 | 必填 | 显示名称、英文 `account_id`、行业预设包（`tech-indie` / `lifestyle-travel` / `general`）、内容形态与发布节奏 |
| 微信 `AppID` 与 `AppSecret` | 按档位 | 在公众号后台「设置与开发 → 基本配置」获取；先选 `L0_local_export` 成品包模式可暂不填写 |
| 固定 IP 云服务器 | 按档位 | 只有 7x24 无人值守云端运行或固定出口白名单才需要；没有服务器可从 L0/L1 起步 |

## 3 步开始使用

### 1. 安装

```bash
git clone <YOUR_GITHUB_REPO_URL> wechat-auto-ops-mcp
cd wechat-auto-ops-mcp
pip install -e .
```

容器部署方式见 [docs/guides/gemini.md](docs/guides/gemini.md) 或仓库根目录 `docker-compose.yml`。

### 2. 生成模板并填写

```bash
wechat-ops init
```

该命令会在 `~/.wechat-ops-mcp/` 生成两份文件，不会覆盖你已有的数据：
- `~/.wechat-ops-mcp/wechat-ops.yaml`：脱敏配置模板，每个字段都写明了是否必填、全部候选项和示例。随时关闭终端去查信息，回来接着填即可。
- `~/.wechat-ops-mcp/secrets/mcp_accounts.json`：`0600` 权限的密钥占位模板。

如果选了 `L1_local_direct` / `L2_proxy` / `L3_cloud_direct` / `L3_relay`，用隐藏输入命令写入密钥（不要填进 `wechat-ops.yaml`）：

```bash
wechat-ops set-secret --account my-tech-account
```

### 3. 一次校验并生效

```bash
# 先预览校验结果，不改磁盘（推荐）
wechat-ops apply --dry-run

# L0 离线模式直接生效
wechat-ops apply --offline

# 已录入密钥并配好网络时，联网体检并生效
wechat-ops apply
```

命令会一次报出所有配置错误；校验通过后，自动创建公众号目录、编译各 AI 平台配置文件到 `~/.wechat-ops-mcp/workflows/clients/`，并运行健康检查。

## 选择你的 AI 平台指南

主 README 不再堆砌各平台的接入细节。找到你正在使用的平台，点进对应指南按步骤操作：

| 你使用的 AI 平台 | 连接方式 | 要不要公网 HTTPS | 实战指南 |
| --- | --- | --- | --- |
| Cursor / Antigravity / Claude Code / OpenCode / Claude Desktop | 本地 `--stdio` | 不需要 | [docs/guides/local-agents.md](docs/guides/local-agents.md) |
| Gemini（网页/手机端定时任务 & 本机 Computer Use） | 远程 HTTPS MCP 或本机 CLI | 定时任务需要 / Computer Use 不需要 | [docs/guides/gemini.md](docs/guides/gemini.md) |
| Muse 云主机（7x24 无人值守主力） | 本地 `--stdio` + `L3_ssh_bridge` | 不需要 | [docs/guides/muse.md](docs/guides/muse.md) |
| 其他未列出的 AI Agent（Windsurf / Cline / ChatGPT / Cherry Studio / Codex 等） | 按能力选用 Stdio / HTTP / CLI | 视平台而定 | [docs/guides/other-agents.md](docs/guides/other-agents.md) |

## 进阶参考文档

| 文档 | 内容 |
| --- | --- |
| [docs/configuration.md](docs/configuration.md) | 配置模板全字段参考、L0 到 L3 出口档位选型、目录结构与三层规则继承 |
| [docs/cli-and-env.md](docs/cli-and-env.md) | 全部 CLI 子命令、`ImageRef` 图片通道、服务端生图与环境变量表 |
| [docs/prompts.md](docs/prompts.md) | 日常推稿、不满意固化规则、编辑对比学习与回滚提示词 |
| [docs/troubleshooting.md](docs/troubleshooting.md) | 常见死坑与报错排错表 |

## 测试与许可

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

License: MIT
