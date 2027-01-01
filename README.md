# wechat-auto-ops-mcp

纯 Python 3.9+ 标准库实现（零第三方强制依赖）的多公众号草稿箱运营核心 MCP 服务。提供 33 个工具、9 个 CLI 子命令、三层规则继承、去 AI 味、防重复日志、Outbox 防丢稿补推与服务端生图句柄（`asset://`）。

[![PyPI](https://img.shields.io/pypi/v/wechat-auto-ops-mcp)](https://pypi.org/project/wechat-auto-ops-mcp/)
[![npm DSH Plugin](https://img.shields.io/npm/v/@leecoocie/dsh-wechat-ops?label=dsh-plugin)](https://www.npmjs.com/package/@leecoocie/dsh-wechat-ops)
[![Python](https://img.shields.io/badge/python-%3E%3D3.9-blue)](https://pypi.org/project/wechat-auto-ops-mcp/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/LICENSE)

[PyPI 包页](https://pypi.org/project/wechat-auto-ops-mcp/) · [npm DSH 插件](https://www.npmjs.com/package/@leecoocie/dsh-wechat-ops) · [GitHub 仓库](https://github.com/coocier/wechat-auto-ops-mcp) · [核心契约文档](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/docs/core-mcp.md)

## 两条硬红线

- **只建草稿，绝不自动发表或删稿**：仅写入微信草稿箱（贴图 `newspic` / 长图文 `news`）或导出本地成品包到 `outbox/`。
- **密钥绝不进对话或配置模板**：微信 `AppSecret` 与生图 API Key 只存 `0600` 权限的本地文件（`wechat-ops set-secret`），或仅放在固定 IP 的 `ssh_bridge` 服务器上。

## 架构：厚核心 + 薄分发

- **核心 MCP 底座（`src/wechat_ops_mcp/`）**：发布在 PyPI 的 [`wechat-auto-ops-mcp`](https://pypi.org/project/wechat-auto-ops-mcp/)，所有支持标准 stdio MCP 的客户端共享这一份核心代码。
- **DeepSeek Harness 插件（`packages/dsh-plugin/`）**：发布在 npm 的 [`@leecoocie/dsh-wechat-ops`](https://www.npmjs.com/package/@leecoocie/dsh-wechat-ops)，直接打包零依赖 Python 核心（免 `git clone`、免 `pip install`），自带 Schemastery 图形化配置与 4 组工具开关。
- **Claude Code Plugin（`packages/claude-plugin/`）**：零代码薄包，通过 `uvx wechat-auto-ops-mcp serve` 自动复用 PyPI 底座，并附带 `SKILL.md` 运营工作流。
- **官方 7x24 流水线（`pipelines/muse/`）**：仓库内唯一维护的云端无人值守自动化方案（Muse + `ssh_bridge`）。
- **其他平台踩坑笔记（`docs/platform-notes/`）**：记录实测坑点、瓶颈与接入经验，不做多平台核心代码适配。

> 重构前的多平台/HTTP 版本已保存在本地 git tag `v1.0-multi-platform`，可按需查阅历史实现。

## 按你的工具 30 秒接入

| 你使用的工具 | 推荐入口 | 详情文档 |
| --- | --- | --- |
| **DeepSeek Harness (`dsh`)** | `dsh plugin --profile web add @leecoocie/dsh-wechat-ops` | [DSH 插件说明](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/packages/dsh-plugin/README.md) |
| **Claude Code** | `/plugin marketplace add coocier/wechat-auto-ops-mcp` | [Claude Code Plugin 说明](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/packages/claude-plugin/README.md) |
| **Cursor / Cherry Studio / Antigravity / Claude Desktop** | 标准 `mcpServers` + `uvx wechat-auto-ops-mcp serve` | 下方 JSON 配置 |
| **OpenCode** | `opencode.json` (`type: "local"`) + `uvx wechat-auto-ops-mcp serve` | 下方 OpenCode 配置 |
| **7x24 无人值守云端自动化** | Muse 云主机 + `ssh_bridge` | [Muse 流水线指南](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/pipelines/muse/README.md) |

### 1. 通用 MCP 客户端（Cursor / Cherry Studio / Antigravity / Claude Desktop）

先安装 [`uv`](https://docs.astral.sh/uv/)（或改用 `pip install wechat-auto-ops-mcp` 后把命令换成 `python3 -m wechat_ops_mcp serve`）：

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

### 2. OpenCode（`~/.config/opencode/opencode.json`）

OpenCode 的配置结构与 `mcpServers` 不同，使用 `mcp` 顶层键、`command` 数组与 `environment`（路径请写绝对路径）：

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "wechat-auto-ops": {
      "type": "local",
      "command": ["uvx", "wechat-auto-ops-mcp", "serve"],
      "enabled": true,
      "environment": {
        "WECHAT_OPS_HOME": "/Users/<你的用户名>/.wechat-ops-mcp"
      }
    }
  }
}
```

> 锁定单个公众号时，在 `args` / `command` 末尾加上 `"--account", "<account_id>"`。不想走 PyPI 时，也可直接用 `uvx --from git+https://github.com/coocier/wechat-auto-ops-mcp.git wechat-auto-ops-mcp serve`。

### 3. DeepSeek Harness（DSH）插件

需要 Node `>= 20`、DSH `>= 0.4.0-rc.2`、`Python >= 3.9`：

```bash
dsh plugin --profile web add @leecoocie/dsh-wechat-ops
# 新版本发布未满 24 小时时可显式指定版本号安装：
dsh plugin --profile web add @leecoocie/dsh-wechat-ops@0.1.1
```

默认开启全部 4 组 33 个工具（含 `ruleIteration`），配置说明与 `@deepseek-ai/dsh-schedule` 定时联动见 [packages/dsh-plugin/README.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/packages/dsh-plugin/README.md)。

### 4. Claude Code Plugin

需要安装 `uv`：

```text
/plugin marketplace add coocier/wechat-auto-ops-mcp
/plugin install wechat-auto-ops@wechat-auto-ops
```

详情见 [packages/claude-plugin/README.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/packages/claude-plugin/README.md)。

## 本地初始化与出口模式

```bash
pip install wechat-auto-ops-mcp
# 或免安装直接运行：uvx wechat-auto-ops-mcp <子命令>

wechat-ops init            # 生成 ~/.wechat-ops-mcp/wechat-ops.yaml 与 0600 密钥模板
wechat-ops apply --offline # 默认 local_export 模式，免密钥校验并创建示例账号
wechat-ops doctor --offline # 体检工作目录、账号、权限与规则
wechat-ops serve           # 启动 stdio MCP 服务（加 --account <id> 可锁死单号）
```

| `delivery_mode` | 适用场景 | 密钥存放位置 |
| --- | --- | --- |
| `local_export`（默认） | 零密钥试用、导出成品包与 30 秒核对卡到 `outbox/` | 无需密钥 |
| `direct` | 本机或固定 IP 机器直连微信草稿箱 API（撞 `40164` 自动存 `outbox/`，`wechat-ops flush` 补推） | 当前机器 `0600` 文件（`wechat-ops set-secret --account <id>`） |
| `ssh_bridge` | AI 跑在动态 IP 云主机，经 SSH 管道借用固定 IP 服务器转发 | 仅放固定 IP 服务器 `0600` 文件 |

接入完成后，在 AI 对话里发一句「调用 `onboarding_status` 检查当前公众号配置状态」即可确认全部 33 个工具已连通。

## 文档导航

### 核心服务、插件与 Muse 流水线
- [docs/core-mcp.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/docs/core-mcp.md)：核心 MCP 契约（33 个工具、9 个 CLI 子命令、3 种 `delivery_mode`、`ImageRef` 与环境变量）
- [packages/dsh-plugin/README.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/packages/dsh-plugin/README.md)：DeepSeek Harness 插件安装、配置与定时联动
- [packages/dsh-plugin/MARKET_SUBMISSION.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/packages/dsh-plugin/MARKET_SUBMISSION.md)：DSH 插件发布与市场上架清单
- [packages/claude-plugin/README.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/packages/claude-plugin/README.md)：Claude Code Plugin 安装与技能说明
- [pipelines/muse/README.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/pipelines/muse/README.md)：Muse 云主机 + `ssh_bridge` 全流程搭建与验收
- [pipelines/muse/prompts.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/pipelines/muse/prompts.md)：直接发给 Muse 的 4 组提示词
- [docs/troubleshooting.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/docs/troubleshooting.md)：常见死坑与报错排错表

### 其他平台踩坑笔记（仅文档说明，不做代码适配）
- [docs/platform-notes/gemini-scheduled.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/docs/platform-notes/gemini-scheduled.md)：Gemini 网页/手机端定时任务（`chunked` 超时、Base64 截断、Drive 权限与网关维护成本）
- [docs/platform-notes/gemini-computer-use.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/docs/platform-notes/gemini-computer-use.md)：Gemini Computer Use（联网人工审批、依赖电脑常开、近似时间窗）
- [docs/platform-notes/local-ide-agents.md](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/docs/platform-notes/local-ide-agents.md)：Cursor / Claude Code / Antigravity / OpenCode / Claude Desktop（接入要点、缺云端调度、家宽 `40164` IP 漂移）

## 测试与许可

```bash
PYTHONPATH=src python3 -W error::ResourceWarning -m unittest discover -s tests -v
cd packages/dsh-plugin && npm test
```

License: [MIT](https://github.com/coocier/wechat-auto-ops-mcp/blob/main/LICENSE)
