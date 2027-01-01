import type { ParameterSchemaSpec } from '@deepseek-ai/dsh-tools'
import type { ResolvedConfig } from './config.js'

export type ToolGroup = 'core' | 'guides' | 'logs' | 'ruleIteration'
export type ToolScope = 'global' | 'account'

export interface ToolCatalogEntry {
  readonly rawName: string
  readonly group: ToolGroup
  readonly scope: ToolScope
  readonly description: string
  readonly parameters: ParameterSchemaSpec
  readonly readonlySafe: boolean
  readonly mutatesConfig?: boolean
}

const ACCOUNT_ID_DESC = '公众号 account_id（可通过 list_accounts 查看；若通过配置锁定单号则可省略，传入其他账号会被硬拦截）'

/**
 * Complete parity catalog for all 33 tools in `src/wechat_ops_mcp/mcp_server.py::TOOL_SPECS`.
 * Hard red line: zero publish / delete-draft tools are ever declared here.
 */
export const TOOL_CATALOG: readonly ToolCatalogEntry[] = [
  // ---- core (14) ----
  {
    rawName: 'list_accounts',
    group: 'core',
    scope: 'global',
    description: '列出所有已配置公众号（0 账号冷启动时返回 unconfigured 引导信息）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'onboarding_status',
    group: 'core',
    scope: 'global',
    description: '查看全局初始化状态：已配账号、凭证就绪情况、出口模式与下一步引导',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'list_domain_presets',
    group: 'core',
    scope: 'global',
    description: '列出内置行业预设包（科技/出行/通用），含推荐人设、红线与信源池',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'upsert_account_config',
    group: 'core',
    scope: 'global',
    description: '幂等创建或更新一个公众号配置（profile/manual/sources/style_overrides，绝不覆盖已有 logs/，绝不接收 AppSecret）',
    parameters: {
      account_id: { type: 'string', required: true, description: '小写字母/数字/-/_ 唯一标识' },
      name: { type: 'string', required: true, description: '公众号显示名称' },
      preset: { type: 'string', description: '行业预设包 ID（tech-indie / lifestyle-travel / general）' },
      description: { type: 'string', description: '公众号一句话简介' },
      positioning: { type: 'string', description: '核心定位' },
      audience: { type: 'string', description: '目标读者' },
      persona: { type: 'string', description: '语气人设' },
      forbidden_topics: { type: 'string', description: '明确不写的话题与红线' },
      content_modes: { type: 'array', items: { type: 'string', enum: ['tietu', 'article'] } },
      schedule_mode: { type: 'string', enum: ['shifts', 'weekly', 'adhoc'] },
      image_policy: { type: 'string', enum: ['host_native', 'server_generate', 'local_file', 'manual_photo'] },
      deai_skills: { type: 'array', items: { type: 'string' } },
      focus_regions: { type: 'array', items: { type: 'string' } },
      collections: { type: 'array', items: { type: 'string' } },
      sources: { type: 'array', items: { type: 'json' }, description: '信源列表（字符串或 {category,name,url,signal,freshness,note} 对象）' },
      freshness_days: { type: 'integer' },
    },
    readonlySafe: false,
    mutatesConfig: true,
  },
  {
    rawName: 'get_effective_rules',
    group: 'core',
    scope: 'account',
    description: '读取三层继承合并后的生效规则视图（profile硬参数 + style_overrides软品味 + 共享规范）',
    parameters: {
      skill: { type: 'string', enum: ['tietu_base', 'article_base', 'ops_methodology'] },
    },
    readonlySafe: true,
  },
  {
    rawName: 'get_status',
    group: 'core',
    scope: 'account',
    description: '查看指定公众号状态、凭证就绪情况与防重复日志末尾15行',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'get_run_instructions',
    group: 'core',
    scope: 'account',
    description: '动态生成指定公众号的完整执行指令',
    parameters: {
      shift: { type: 'string', description: '班次键名（仅 shifts 模式生效）' },
    },
    readonlySafe: true,
  },
  {
    rawName: 'generate_image',
    group: 'core',
    scope: 'global',
    description: '服务端生成图片并返回短句柄 asset://<id>（像素 0 字节经过大模型上下文）',
    parameters: {
      prompt: { type: 'string', required: true, description: '完整生图提示词' },
      size: { type: 'string', description: '尺寸，如 1024x1536（3:4 竖版）或 1024x1024' },
      provider: { type: 'string', description: '可选：指定 config.json 中配置的 provider 名称' },
    },
    readonlySafe: false,
  },
  {
    rawName: 'check_wechat',
    group: 'core',
    scope: 'account',
    description: '只读检查指定公众号草稿箱接口是否可用（draft/count）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'list_wechat_drafts',
    group: 'core',
    scope: 'account',
    description: '只读盘点指定公众号草稿箱列表（draft/batchget）',
    parameters: {
      offset: { type: 'integer' },
      count: { type: 'integer' },
    },
    readonlySafe: true,
  },
  {
    rawName: 'push_wechat_tietu',
    group: 'core',
    scope: 'account',
    description: '推送贴图（newspic）到指定公众号草稿箱（只建草稿绝不发表；local_export 自动导出成品包，direct 遇 40164 自动暂存 Outbox）。图片支持本地路径/file://、asset://、https:// 与 base64。',
    parameters: {
      title: { type: 'string', required: true },
      content: { type: 'string', required: true },
      author: { type: 'string' },
      image_base64: { type: 'string', description: '单图引用（file:// / asset:// / https:// / base64）' },
      images: { type: 'array', items: { type: 'string' }, description: '多图引用数组' },
      export_only: { type: 'boolean', description: '可选：强制仅导出本地成品包' },
    },
    readonlySafe: false,
  },
  {
    rawName: 'push_wechat_article',
    group: 'core',
    scope: 'account',
    description: '推送长图文（news）到指定公众号草稿箱（只建草稿绝不发表；local_export 自动导出成品包，direct 遇 40164 自动暂存 Outbox）。',
    parameters: {
      title: { type: 'string', required: true },
      author: { type: 'string' },
      digest: { type: 'string' },
      content_html: { type: 'string', required: true },
      images: { type: 'array', items: { type: 'string' } },
      cover_base64: { type: 'string', required: true, description: '封面图引用（file:// / asset:// / https:// / base64）' },
      content_source_url: { type: 'string' },
      export_only: { type: 'boolean' },
    },
    readonlySafe: false,
  },
  {
    rawName: 'list_outbox',
    group: 'core',
    scope: 'global',
    description: '查看本地 Outbox 暂存/导出任务列表（local_export 或 direct 40164 pending_ip）',
    parameters: {
      account_id: { type: 'string', description: '可选：按账号过滤' },
      status: { type: 'string', description: '可选：exported/pending_ip/failed/pushed' },
    },
    readonlySafe: true,
  },
  {
    rawName: 'retry_outbox',
    group: 'core',
    scope: 'account',
    description: '幂等补推指定账号 Outbox 中的 pending_ip/failed 任务（无需重跑生图与写稿）',
    parameters: {
      job_id: { type: 'string', description: '可选：指定单个 job_id' },
    },
    readonlySafe: false,
  },

  // ---- guides (6) ----
  {
    rawName: 'get_account_profile',
    group: 'guides',
    scope: 'account',
    description: '读取指定公众号的清单文档（profile.md）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'get_operations_manual',
    group: 'guides',
    scope: 'account',
    description: '读取指定公众号的运营手册全文（manual.md）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'get_tietu_skill',
    group: 'guides',
    scope: 'account',
    description: '读取贴图规范并附带该号 profile 参数与 style_overrides 覆写',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'get_source_rules',
    group: 'guides',
    scope: 'account',
    description: '读取指定公众号的信源清单与筛选规则（sources.md）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'get_shared_skill',
    group: 'guides',
    scope: 'global',
    description: '读取共享规范（tietu_base=贴图规范，article_base=长图文规范，ops_methodology=通用运营方法论）',
    parameters: {
      name: { type: 'string', required: true, enum: ['tietu_base', 'article_base', 'ops_methodology'] },
    },
    readonlySafe: true,
  },
  {
    rawName: 'get_deai_skills',
    group: 'guides',
    scope: 'global',
    description: '读取去 AI 味规范全文（可选按 account_id 只读该号已启用的去 AI 味规范）',
    parameters: {
      account_id: { type: 'string', description: '可选：按该号 profile.md 的 deai_skills 过滤' },
    },
    readonlySafe: true,
  },

  // ---- logs (8) ----
  {
    rawName: 'get_daily_log',
    group: 'logs',
    scope: 'account',
    description: '读取指定公众号的防重复日志（logs/daily_log.md）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'get_analysis_log',
    group: 'logs',
    scope: 'account',
    description: '读取指定公众号的数据分析日志（logs/analysis_log.md）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'get_topic_pool',
    group: 'logs',
    scope: 'account',
    description: '读取指定公众号的选题池（logs/topic_pool.md）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'get_pending',
    group: 'logs',
    scope: 'account',
    description: '读取指定公众号的待确认清单（logs/pending.md）',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'append_daily_log',
    group: 'logs',
    scope: 'account',
    description: '向指定公众号的防重复日志追加记录',
    parameters: { text: { type: 'string', required: true } },
    readonlySafe: false,
  },
  {
    rawName: 'append_analysis_log',
    group: 'logs',
    scope: 'account',
    description: '向指定公众号的数据分析日志追加记录',
    parameters: { text: { type: 'string', required: true } },
    readonlySafe: false,
  },
  {
    rawName: 'append_topic_pool',
    group: 'logs',
    scope: 'account',
    description: '向指定公众号的选题池追加记录',
    parameters: { text: { type: 'string', required: true } },
    readonlySafe: false,
  },
  {
    rawName: 'append_pending',
    group: 'logs',
    scope: 'account',
    description: '向指定公众号的待确认清单追加事项',
    parameters: { text: { type: 'string', required: true } },
    readonlySafe: false,
  },

  // ---- ruleIteration (5) ----
  {
    rawName: 'apply_rule_update',
    group: 'ruleIteration',
    scope: 'account',
    description: '受控修改账号硬参数（profile_params）或软品味槽位（style_overrides），自动快照并写 rule_changelog.tsv',
    parameters: {
      target: { type: 'string', required: true, enum: ['profile_params', 'style_overrides', 'manual', 'sources'] },
      updates: { type: 'json', required: true, description: 'profile_params/style_overrides 传 JSON 对象；manual/sources 传 Markdown 字符串' },
      reason: { type: 'string' },
      verify_metric: { type: 'string' },
    },
    readonlySafe: false,
    mutatesConfig: true,
  },
  {
    rawName: 'learn_from_edit',
    group: 'ruleIteration',
    scope: 'account',
    description: '对比 AI 初稿与用户修改终稿，提取偏好差异；apply=true 时写入 style_overrides.md（最多保留3组范例）',
    parameters: {
      ai_draft: { type: 'string', required: true },
      user_final: { type: 'string', required: true },
      target: { type: 'string', description: 'copy / cover_prompt / title' },
      apply: { type: 'boolean' },
      candidate_rules: { type: 'array', items: { type: 'string' } },
    },
    readonlySafe: false,
  },
  {
    rawName: 'list_rule_history',
    group: 'ruleIteration',
    scope: 'account',
    description: '列出指定公众号可回滚的规则历史快照',
    parameters: {},
    readonlySafe: true,
  },
  {
    rawName: 'rollback_rule_update',
    group: 'ruleIteration',
    scope: 'account',
    description: '回滚指定公众号规则至上一版或指定 snapshot_id 快照',
    parameters: {
      snapshot_id: { type: 'string' },
    },
    readonlySafe: false,
    mutatesConfig: true,
  },
  {
    rawName: 'audit_rules',
    group: 'ruleIteration',
    scope: 'account',
    description: '审计指定公众号 style_overrides.md 是否存在体积膨胀、重复规则或范例超限',
    parameters: {},
    readonlySafe: true,
  },
]

export interface SelectedTool extends ToolCatalogEntry {
  readonly modelName: string
  readonly resolvedParameters: ParameterSchemaSpec
}

export function selectEnabledTools(config: ResolvedConfig): SelectedTool[] {
  const result: SelectedTool[] = []
  for (const entry of TOOL_CATALOG) {
    if (!config.toolGroups[entry.group]) continue
    if (config.readonlyConfig && entry.mutatesConfig) continue

    const params: ParameterSchemaSpec = { ...entry.parameters }
    if (entry.scope === 'account') {
      if (config.account) {
        params.account_id = {
          type: 'string',
          description: `当前会话已锁定为 ${config.account}（可省略；传入其他账号将被拒绝）`,
        }
      } else {
        params.account_id = {
          type: 'string',
          required: true,
          description: ACCOUNT_ID_DESC,
        }
      }
    }

    result.push({
      ...entry,
      modelName: `${config.toolPrefix}${entry.rawName}`,
      resolvedParameters: params,
    })
  }
  return result
}
