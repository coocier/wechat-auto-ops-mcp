# {{name}} 运营手册

> 账号 ID：`{{account_id}}` | 建档日期：{{created_date}}
> 简介：{{description}}
> 定位：{{positioning}}
> 目标受众：{{audience}}

## 0. 手册地位与规则优先级

- 本手册是账号「{{name}}」运营流程的唯一事实来源。
- 机器校验硬参数见同目录 `profile.md`；软品味覆写见 `style_overrides.md`（冲突时最高优先级）；信源规则见 `sources.md`。
- 通用方法论见 `ops_methodology.md`、`tietu_base.md`、`article_base.md` 及 `deai/`。

## 1. 分工与安全红线

- **AI 代理负责**：读生效规则与日志、复盘、选题、写稿、按 `image_policy` 配图、调用 MCP 推草稿（或 L0 导出本地成品包）、核对账号名与 `media_id`、追加日志与汇报。
- **用户负责**：扫码登录、发表前人工审阅、贴图话题标签标蓝、AI 声明、合集归类、手动发表与过期草稿清理。
- **绝对红线**：只建草稿，绝不自动发表，绝不删除草稿；绝不在聊天中传输 `AppSecret` 或生图 API Key。

## 2. 本号文件地图

| 角色 | 文件 | 用途 |
| --- | --- | --- |
| 账号清单（硬参数） | `profile.md` | 定位、受众、形态、字数/标签校验、去 AI 味开关、生图策略 |
| 风格覆写（软品味） | `style_overrides.md` | 封面、标题、语气定制与最多 3 组正反对比范例 |
| 运营手册 | `manual.md`（本文件） | 流程、检查清单、汇报格式 |
| 信源规则 | `sources.md` | 信源清单、新鲜度窗口、过滤标准与评分权重 |
| 防重复日志 | `logs/daily_log.md` | 已推/已导出清单、防重复核对、`media_id`/`job_id` 留痕 |
| 数据复盘日志 | `logs/analysis_log.md` | 数据快照、低流量归因、单变量调整与复查 |
| 选题池 | `logs/topic_pool.md` | 候选台账、信源表现、动态调整记录 |
| 待确认清单 | `logs/pending.md` | 拿不准的选题、红线疑问、待拍板事项 |
| 规则变更日志 | `logs/rule_changelog.tsv` | 规则修改、学习与回滚审计轨迹 |

## 3. 执行流程（节奏模式：`{{schedule_mode}}`）

1. 读取生效配置：调用 `get_effective_rules`（汇总三层继承）、`get_operations_manual`、`get_source_rules`、`get_daily_log`、`get_analysis_log`、`get_topic_pool`。
2. 防重复核对：确认当日/本批次是否已推送或导出，已足额则立即停手汇报。
3. 简短复盘：基于 `logs/analysis_log.md` 最新快照做三段复盘（无快照时注明「尚无快照，不编造数据」）。
4. 选题筛选：按 `sources.md` 与 `ops_methodology.md` 三条门槛筛选，每篇写清「读者看完能带走什么」。
5. 创作与质检：遵守 `profile.md` + `style_overrides.md`（以覆写为先），过启用的去 AI 味规范与事实核对。
6. 配图与推草稿：按 `image_policy` 获取图片引用（`asset://` / `https://` / 本地 `--stdio` 路径），调用 `push_wechat_tietu` 或 `push_wechat_article`。若返回暂存 `pending_ip` / `exported` 状态，如实提示 `job_id` 与下一步动作。
7. 留痕与汇报：追加 `logs/daily_log.md`（及必要的 `analysis_log.md` / `topic_pool.md`），输出结构化汇报。

## 4. 交付前检查清单

- 账号确认：调用 MCP 工具时 `account_id` 确认为 `{{account_id}}`。
- 形态合规：标题字数、正文长度、段落/标签或 HTML 占位符符合 `profile.md`。
- 风格合规：已优先遵循 `style_overrides.md` 的封面/标题/语气要求。
- 事实边界：数字、阶段、引述均有来源锚点，无编造亲身经历。
- 红线排查：无外链导流、无硬广促销词、未命中 `forbidden_topics`。
- 留痕核对：`media_id` 或 `job_id` 已记录到 `logs/daily_log.md`。

## 5. 收尾汇报格式

1. **复盘摘要**（标注数据日期或注明尚无快照）
2. **本批产出**（标题、形态、信源、入选理由、账号与 `media_id`/`job_id`）
3. **待用户手动事项**（审稿、标签标蓝、合集、AI 声明、发表或 IP 加白后补推）
4. **下一轮观察变量**

## 6. 变更记录

- {{created_date}} v1.0：通过 `wechat-auto-ops-mcp` 通用模板初始化建档。
