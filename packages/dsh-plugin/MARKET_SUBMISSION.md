# DeepSeek Harness 插件发布与市场上架清单

本文档提供 `@leecoocie/dsh-wechat-ops` 从本地分支走向 npm 公开包、GitHub `dsh-plugin` 标签与各大社区市场收录的可复制步骤。**所有外网发布动作均需你本人确认后执行。**

## 1. 发布前本地检查（已完成本地实证）

在 `packages/dsh-plugin/` 目录确认以下检查全部通过：

```bash
cd packages/dsh-plugin
npm test
npm run test:cli
npm pack --dry-run
```

检查要点：
- `npm pack --dry-run` 仅包含 `dist/`、`python/`、`cordis.patch.yml`、`README.md`、`LICENSE`、`package.json`。
- 不含 `src/`、`test/`、`node_modules/`、`secrets/`、`*.tgz`。
- 仓库内 Python 核心测试全绿：`PYTHONPATH=src python3 -W error::ResourceWarning -m unittest discover -s tests -v`。

## 2. 发布到 npm 公开仓库

```bash
# 1. 登录 npm（确保账号有 @leecoocie scope 的发布权限）
npm login

# 2. 发布公开包（prepack 会自动执行 build 与 sync:python）
cd packages/dsh-plugin
npm publish --access public

# 3. 核验上线
npm view @leecoocie/dsh-wechat-ops version
```

> 建议使用仅限 CI/发布权限的 granular npm token，避免暴露全账号权限。

## 3. 推送分支并给 GitHub 仓库打标签

1. 将 `feat/dsh-plugin` 分支推送到远端（或按需合入 `main` / 拆为独立仓库）：
   ```bash
   git push -u origin feat/dsh-plugin
   ```
2. 在 GitHub 仓库 `https://github.com/coocier/wechat-auto-ops-mcp` 右侧 About -> Topics 添加标签：
   - `dsh-plugin`
   - `deepseek-harness`

## 4. 提交到社区插件市场（`dsh.so` / `dsh-suite` / `dsh-market`）

在对应目录仓库的 `plugin-submission` Issue / PR 中可直接复制以下信息：

| 字段 | 填写内容 |
| --- | --- |
| **npm Package Name** | `@leecoocie/dsh-wechat-ops` |
| **GitHub Repository** | `coocier/wechat-auto-ops-mcp`（子目录：`packages/dsh-plugin`） |
| **One-Line Description (EN)** | Bundled zero-dependency WeChat Official Account draft-only ops plugin with tool-group context control, Outbox 40164 recovery, and `@deepseek-ai/dsh-schedule` guidance. |
| **One-Line Description (ZH)** | 内置零依赖核心的多公众号草稿箱运营插件（只建草稿绝不发表），支持按组开关工具、Outbox 防丢稿补推及官方定时调度联动指引。 |
| **Category** | `tools` / `automation` |
| **Value Proposition** | Reuses the pure-stdlib Python `wechat-auto-ops-mcp` core as a single source of truth (zero `pip install`), keeps secrets strictly out of `cordis.patch.yml`, and controls prompt context via 4 toggleable tool groups. |
| **Minimum DSH Version** | `>=0.4.0-rc.2` |
| **Verification** | Passed `@deepseek-ai/dsh-plugin-market-index` Format 1 validation, `npm pack` tarball audit, real `dsh plugin add/remove` lifecycle, and end-to-end `local_export` outbox bundle generation. |

## 5. 启用 DSH 内置 Discover 自定义索引源

仓库已提供通过官方 `@deepseek-ai/dsh-plugin-market-index` 严格校验的 Format 1 索引文件：`packages/dsh-plugin/market/index.json`。

将分支合入并发布 npm 后，把该文件的 raw HTTPS 地址（或 GitHub Pages 地址）填入：

`DSH Web -> Plugins -> Experimental plugins -> Custom plugin indexes -> Discover -> Index sources -> Add index source`

> 注意：每次发布新版本前，请同步更新 `package.json` 的 `version` 以及 `market/index.json` 中对应的 `version` 与 `publishTimestamp`（Unix 秒级整数）。
