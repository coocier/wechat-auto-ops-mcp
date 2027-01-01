# wechat-auto-ops-mcp

纯 Python 3.9+ 标准库实现（零第三方强制依赖）的多公众号草稿箱运营核心 MCP 服务，外加一条**唯一官方维护的 Muse 自动化流水线**。

本项目把「核心能力」和「平台自动化流水线」彻底拆开：
- **核心 MCP 服务（`src/wechat_ops_mcp/`）**：平台无关的 stdio MCP，包含多号档案、三层规则继承、去 AI 味、防重复日志、草稿箱读写、Outbox 防丢稿补推和服务端生图句柄（`asset://`）。不管你用什么 AI 工具，都可以直接拿走这一层自己编排自动化。
- **DeepSeek Harness 插件（`packages/dsh-plugin/`）**：已发布到 npm 为 [`@leecoocie/dsh-wechat-ops`](https://www.npmjs.com/package/@leecoocie/dsh-wechat-ops)。以薄壳 TypeScript Cordis 插件直接打包零依赖 Python 核心（免 `git clone`、免 `pip install`），提供 Schemastery 图形化配置、4 组可开关工具与 `@deepseek-ai/dsh-schedule` 定时联动指引。
- **官方流水线（`pipelines/muse/`）**：代码和流程层面只维护完成度最高的 **Muse + `ssh_bridge`** 这一条 7x24 无人值守路径。
- **其他平台踩坑笔记（`docs/platform-notes/`）**：只写实测坑点、瓶颈和自建思路，仓库内不做多平台代码适配。

两条硬红线：
- 只建草稿（贴图 `newspic` / 长图文 `news`）或导出本地成品包，绝不自动发表，绝不删除草稿。
- 绝不把微信 `AppSecret` 或生图 API Key 写入配置模板或发进 AI 对话；密钥只存 `0600` 权限的本地文件。

> 重构前的多平台/HTTP 版本已保存在本地 git tag `v1.0-multi-platform`，可按需查阅历史实现。

## 选择你的使用路径

| 你的目标 | 从哪里开始 |
| --- | --- |
| 在 DeepSeek Harness 中一键安装插件（免 clone、免 pip） | [packages/dsh-plugin/README.md](packages/dsh-plugin/README.md) |
| 在 Claude Code 中通过 `/plugin` 一键安装（走 PyPI `uvx`） | [packages/claude-plugin/README.md](packages/claude-plugin/README.md) |
| 直接照抄一条 7x24 无人值守全自动流水线（推荐） | [pipelines/muse/README.md](pipelines/muse/README.md) |
| 只拿核心 stdio MCP，接到自己喜欢的 AI 工具上 | [docs/core-mcp.md](docs/core-mcp.md) |
| 看看其他 AI 工具自建自动化会踩哪些坑 | 下方「其他平台踩坑笔记」 |

## 快速体验核心 MCP（3 步）

通过 PyPI 免 clone 启动（推荐，适用于 Cursor / Cherry Studio / OpenCode / Claude Code / Claude Desktop 等所有标准 MCP 客户端）：

```bash
pip install wechat-auto-ops-mcp
# 或免安装直接运行（需安装 uv）：
uvx wechat-auto-ops-mcp serve
```

通用 MCP 客户端 JSON 配置示例：

```json
{
  "mcpServers": {
    "wechat-auto-ops": {
      "command": "uvx",
      "args": ["wechat-auto-ops-mcp", "serve"]
    }
  }
}
```

从源码安装（开发调试）：

```bash
git clone https://github.com/coocier/wechat-auto-ops-mcp.git
cd wechat-auto-ops-mcp
pip install -e .

wechat-ops init            # 生成 ~/.wechat-ops-mcp/wechat-ops.yaml 与 0600 密钥模板
wechat-ops apply --offline # 默认 local_export 模式，免密钥校验并创建示例账号
wechat-ops serve           # 启动核心 stdio MCP 服务（加 --account <id> 可锁死单号）
```

如需直推微信草稿箱：
- Muse 云主机：`delivery_mode: ssh_bridge`（密钥只放固定 IP 服务器，见 [pipelines/muse/README.md](pipelines/muse/README.md)）。
- 本机或固定 IP 机器直连：`delivery_mode: direct` + `wechat-ops set-secret --account <account_id>`。

## DeepSeek Harness 插件一键安装

已发布至 npm：[`@leecoocie/dsh-wechat-ops`](https://www.npmjs.com/package/@leecoocie/dsh-wechat-ops)（需要 Node `>= 20`、DSH `>= 0.4.0-rc.2`、`Python >= 3.9`）。

```bash
dsh plugin --profile web add @leecoocie/dsh-wechat-ops
# 新版本发布未满 24 小时时可显式指定版本号安装：
dsh plugin --profile web add @leecoocie/dsh-wechat-ops@0.1.1
```

配置项说明、默认开启的 4 组 33 个工具（含 `ruleIteration`）以及 `@deepseek-ai/dsh-schedule` 定时运营联动用法，见 [packages/dsh-plugin/README.md](packages/dsh-plugin/README.md)。

## Claude Code Plugin 一键安装

基于 PyPI [`wechat-auto-ops-mcp`](https://pypi.org/project/wechat-auto-ops-mcp/)（需安装 `uv`），零代码复用核心服务：

```text
/plugin marketplace add coocier/wechat-auto-ops-mcp
/plugin install wechat-auto-ops@wechat-auto-ops
```

详情见 [packages/claude-plugin/README.md](packages/claude-plugin/README.md)。

## 文档导航

### 核心服务、DSH 插件与 Muse 流水线
- [docs/core-mcp.md](docs/core-mcp.md)：核心 MCP 契约（33 个工具、9 个 CLI 子命令、3 种 `delivery_mode`、`ImageRef` 与环境变量）
- [packages/dsh-plugin/README.md](packages/dsh-plugin/README.md)：DeepSeek Harness 插件安装、配置与定时联动
- [packages/dsh-plugin/MARKET_SUBMISSION.md](packages/dsh-plugin/MARKET_SUBMISSION.md)：DSH 插件发布与市场上架清单
- [packages/claude-plugin/README.md](packages/claude-plugin/README.md)：Claude Code Plugin 安装与技能说明
- [pipelines/muse/README.md](pipelines/muse/README.md)：Muse 云主机 + `ssh_bridge` 全流程搭建与验收
- [pipelines/muse/prompts.md](pipelines/muse/prompts.md)：直接发给 Muse 的 4 组提示词
- [docs/troubleshooting.md](docs/troubleshooting.md)：常见死坑与报错排错表

### 其他平台踩坑笔记（仅文档说明，不做代码适配）
- [docs/platform-notes/gemini-scheduled.md](docs/platform-notes/gemini-scheduled.md)：Gemini 网页/手机端定时任务（`chunked` 超时、Base64 截断、Drive 权限与网关维护成本）
- [docs/platform-notes/gemini-computer-use.md](docs/platform-notes/gemini-computer-use.md)：Gemini Computer Use（联网人工审批、依赖电脑常开、近似时间窗）
- [docs/platform-notes/local-ide-agents.md](docs/platform-notes/local-ide-agents.md)：Cursor / Claude Code / Antigravity / OpenCode / Claude Desktop（接入要点、缺云端调度、家宽 `40164` IP 漂移）

## 测试与许可

```bash
PYTHONPATH=src python3 -W error::ResourceWarning -m unittest discover -s tests -v
cd packages/dsh-plugin && npm test
```

License: MIT
