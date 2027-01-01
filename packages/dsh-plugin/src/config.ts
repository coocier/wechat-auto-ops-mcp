import z from '@deepseek-ai/schemastery'

export type DeliveryMode = 'local_export' | 'direct' | 'ssh_bridge'

export interface ToolGroupsConfig {
  core?: boolean
  guides?: boolean
  logs?: boolean
  ruleIteration?: boolean
}

export interface Config {
  pythonPath?: string
  opsHome?: string
  account?: string
  deliveryMode?: DeliveryMode
  readonlyConfig?: boolean
  toolPrefix?: string
  toolGroups?: ToolGroupsConfig
  enableGuidance?: boolean
  enableScheduleGuidance?: boolean
  requestTimeoutMs?: number
  wechatApiBase?: string
  wechatProxyUrl?: string
  sshHost?: string
  sshUser?: string
  sshPort?: number
  sshKeyPath?: string
}

export interface ResolvedToolGroups {
  core: boolean
  guides: boolean
  logs: boolean
  ruleIteration: boolean
}

export interface ResolvedConfig {
  pythonPath: string
  opsHome?: string
  account?: string
  deliveryMode?: DeliveryMode
  readonlyConfig: boolean
  toolPrefix: string
  toolGroups: ResolvedToolGroups
  enableGuidance: boolean
  enableScheduleGuidance: boolean
  requestTimeoutMs: number
  wechatApiBase?: string
  wechatProxyUrl?: string
  sshHost?: string
  sshUser?: string
  sshPort?: number
  sshKeyPath?: string
}

/**
 * Intentionally excludes ALL secret fields (AppSecret, API keys, relay tokens).
 * Because cordis.patch.yml is plaintext and uses full-line replacement,
 * credentials must stay in 0600 local files managed by `wechat-ops set-secret`
 * or on the user's fixed-IP SSH bridge host.
 */
export const Config = z.object({
  pythonPath: z.string().default('python3').description('Python >= 3.9 可执行文件路径（默认 python3）'),
  opsHome: z.string().description('覆盖 WECHAT_OPS_HOME 数据目录（默认 ~/.wechat-ops-mcp）'),
  account: z.string().description('可选：将当前会话锁定到单个公众号 account_id（传入其他账号会被硬拦截）'),
  deliveryMode: z.union([
    z.const('local_export'),
    z.const('direct'),
    z.const('ssh_bridge'),
  ]).description('可选：临时覆盖微信出口模式（默认读取 config.json，未配置时为 local_export）'),
  readonlyConfig: z.boolean().default(false).description('开启后锁定配置与规则修改工具（MCP_READONLY_CONFIG=1）'),
  toolPrefix: z.string().default('wechat_ops_').description('注册到 DSH 的工具名前缀，防止与其他插件重名'),
  toolGroups: z.object({
    core: z.boolean().default(true).description('核心建号、规则读取、生图、草稿箱与 Outbox 工具（14 个）'),
    guides: z.boolean().default(true).description('档案、手册、信源、共享规范与去 AI 味规范（6 个）'),
    logs: z.boolean().default(true).description('防重复日志、复盘日志、选题池与待办清单（8 个）'),
    ruleIteration: z.boolean().default(false).description('规则更新、Diff 学习、快照历史、回滚与膨胀审计（5 个，默认关闭以节省上下文）'),
  }).default({}).description('按组开关暴露给模型的工具，控制上下文开销'),
  enableGuidance: z.boolean().default(true).description('注入精简运营流程与只建草稿/禁索密钥红线'),
  enableScheduleGuidance: z.boolean().default(true).description('注入与官方 @deepseek-ai/dsh-schedule 的定时运营联动指引'),
  requestTimeoutMs: z.natural().min(1000).default(60000).description('单次 MCP 工具调用超时毫秒数（默认 60000）'),
  wechatApiBase: z.string().description('可选：覆盖微信 API 或自定义反代地址（不含鉴权密钥）'),
  wechatProxyUrl: z.string().description('可选：direct 模式静态出口代理 URL'),
  sshHost: z.string().description('可选：ssh_bridge 模式固定 IP 主机'),
  sshUser: z.string().description('可选：ssh_bridge 模式 SSH 用户名'),
  sshPort: z.natural().min(1).max(65535).description('可选：ssh_bridge 模式 SSH 端口'),
  sshKeyPath: z.string().description('可选：ssh_bridge 模式 SSH 私钥文件路径（不填私钥内容）'),
})

export function resolveConfig(raw?: Config): ResolvedConfig {
  const input = raw ?? {}
  const groups = input.toolGroups ?? {}
  const timeout = input.requestTimeoutMs
  return {
    pythonPath: nonEmpty(input.pythonPath) ?? 'python3',
    opsHome: nonEmpty(input.opsHome),
    account: nonEmpty(input.account),
    deliveryMode: input.deliveryMode,
    readonlyConfig: Boolean(input.readonlyConfig),
    toolPrefix: input.toolPrefix ?? 'wechat_ops_',
    toolGroups: {
      core: groups.core ?? true,
      guides: groups.guides ?? true,
      logs: groups.logs ?? true,
      ruleIteration: groups.ruleIteration ?? false,
    },
    enableGuidance: input.enableGuidance ?? true,
    enableScheduleGuidance: input.enableScheduleGuidance ?? true,
    requestTimeoutMs: typeof timeout === 'number' && Number.isFinite(timeout) && timeout >= 1000 ? timeout : 60000,
    wechatApiBase: nonEmpty(input.wechatApiBase),
    wechatProxyUrl: nonEmpty(input.wechatProxyUrl),
    sshHost: nonEmpty(input.sshHost),
    sshUser: nonEmpty(input.sshUser),
    sshPort: typeof input.sshPort === 'number' ? input.sshPort : undefined,
    sshKeyPath: nonEmpty(input.sshKeyPath),
  }
}

function nonEmpty(value: string | undefined): string | undefined {
  if (typeof value !== 'string') return undefined
  const trimmed = value.trim()
  return trimmed.length > 0 ? trimmed : undefined
}
