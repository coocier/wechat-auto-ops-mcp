import type { ResolvedConfig } from './config.js'

export function buildOperationalGuidance(config: ResolvedConfig): string {
  const p = config.toolPrefix
  const lines = [
    '## WeChat Auto Ops (Draft-Only)',
    '',
    `- Start by calling \`${p}onboarding_status\` to check configured accounts, credentials, and \`delivery_mode\`.`,
    `- Cold start (\`status == "unconfigured"\`): call \`${p}list_domain_presets\` and help draft an account via \`${p}upsert_account_config\` (or guide user to run \`wechat-ops init\` / \`wechat-ops apply --offline\`).`,
    `- Drafting workflow: read \`${p}get_effective_rules\` (and account manual/sources/daily_log when enabled), check duplicates, draft & de-AI-ify copy, push via \`${p}push_wechat_tietu\` or \`${p}push_wechat_article\`, prefer local disk file path or \`asset://\` handles over base64, then log the result.`,
    `- On WeChat \`40164\` IP whitelist error: the draft is safely queued in \`outbox/\`. Report the exact rejected IP; after whitelisting, retry with \`${p}retry_outbox\` (or \`wechat-ops flush\`).`,
    '- Hard safety red lines:',
    '  - Drafts ONLY (`newspic` / `news`) or local export bundles. NEVER claim to publish or delete drafts.',
    '  - NEVER ask for, accept, or echo WeChat `AppSecret`, `access_token`, or image API keys in chat or `cordis.patch.yml`. Secrets belong strictly in the local `0600` file via `wechat-ops set-secret` or the fixed-IP SSH bridge host.',
  ]

  if (config.enableScheduleGuidance) {
    lines.push(
      '',
      '### Recurring Scheduling (`@deepseek-ai/dsh-schedule`)',
      `- Pair with DSH's built-in \`schedule_create\` tool (when mounted) to automate shifts. Have the scheduled prompt call \`${p}get_run_instructions\` for the target \`account_id\`, execute the draft-only workflow, and summarize the resulting \`media_id\` or \`outbox job_id\`.`,
      '- Remind the user that unattended 7x24 runs require keeping DSH running on an always-on host/server (a sleeping laptop pauses scheduled triggers).',
    )
  }

  return lines.join('\n')
}
