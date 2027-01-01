import type { Context } from '@deepseek-ai/cordis'
import { defineTool } from '@deepseek-ai/dsh-tools'
import type {} from '@deepseek-ai/dsh-system-prompt'
import { WeChatOpsBridge } from './bridge.js'
import { Config, resolveConfig } from './config.js'
import { buildOperationalGuidance } from './guidance.js'
import { selectEnabledTools } from './tool-catalog.js'

export const name = 'wechat-ops'
export const inject = ['tools']
export { Config, resolveConfig }
export type { Config as WeChatOpsConfig, DeliveryMode, ResolvedConfig, ToolGroupsConfig } from './config.js'
export { TOOL_CATALOG, selectEnabledTools } from './tool-catalog.js'
export { WeChatOpsBridge, resolveBundledPythonDir } from './bridge.js'
export { buildOperationalGuidance } from './guidance.js'

export function apply(ctx: Context, rawConfig: Config = {}): void {
  const config = resolveConfig(rawConfig)
  const bridge = new WeChatOpsBridge(config)
  const selectedTools = selectEnabledTools(config)

  for (const tool of selectedTools) {
    ctx.tools.register(
      defineTool({
        name: tool.modelName,
        description: tool.description,
        parameters: tool.resolvedParameters,
        output: {
          schema: { type: 'string' },
          render: (_args, value) => [{ type: 'text', text: value }],
        },
        timeoutMs: config.requestTimeoutMs,
        ...(tool.readonlySafe ? { isConcurrencySafe: () => true } : {}),
        async execute(args, exec) {
          return bridge.callTool(tool.rawName, args as Record<string, unknown>, exec.signal)
        },
      }),
    )
  }

  if (config.enableGuidance) {
    ctx.inject(['systemPrompt'], (sub) => {
      sub.systemPrompt.section({
        name: 'plugin:wechat-ops',
        order: 3150,
        interpolate: false,
        text: buildOperationalGuidance(config),
      })
    })
  }

  ctx.effect(() => () => bridge.dispose(), 'wechat-ops-bridge')
}
