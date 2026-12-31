---
account_id: {{account_id}}
name: {{name}}
description: {{description}}
positioning: {{positioning}}
audience: {{audience}}
persona: {{persona}}
forbidden_topics: {{forbidden_topics}}
content_modes: {{content_modes}}
default_mode: {{default_mode}}
schedule_mode: {{schedule_mode}}
{{shifts_block}}image_policy: {{image_policy}}
deai_skills: {{deai_skills}}
focus_regions: {{focus_regions}}
workflow_targets: {{workflow_targets}}
tietu:
  title_max_len: {{tietu_title_max_len}}
  content_min_len: {{tietu_content_min_len}}
  content_max_len: {{tietu_content_max_len}}
  min_paragraphs: {{tietu_min_paragraphs}}
  require_hashtags: {{tietu_require_hashtags}}
  max_images: {{tietu_max_images}}
article:
  title_max_len: 64
  digest_max_len: 120
  max_images: 20
collections: {{collections}}
---

# 公众号清单：{{name}}

> 本文件既是服务端强校验参数源（顶部 YAML frontmatter），也是 AI 代理理解账号画像的入口文档。建档日期：{{created_date}}。

## 1. 基础定位与受众

- **账号 ID**：`{{account_id}}`
- **公众号名称**：{{name}}
- **公众号简介**：{{description}}
- **核心定位**：{{positioning}}
- **目标读者**：{{audience}}
- **语气人设**：{{persona}}
- **明确不写**：{{forbidden_topics}}

## 2. 内容形态与生图策略

- **支持形态**：{{content_modes}}（默认：{{default_mode}}）
- **发布节奏**：{{schedule_mode}}
- **配图/生图策略**：`{{image_policy}}`
  - `host_native`：使用宿主 AI 平台内置生图（适合托管型个人助理）
  - `server_generate`：调用 MCP `generate_image` 返回 `asset://` 短句柄（推荐纯云端隔离沙盒，避免 Base64 超限）
  - `local_file`：本地 `--stdio` 模式直接传磁盘路径（零上下文膨胀）
  - `manual_photo`：使用人工实拍或自有图库
- **启用去 AI 味技能**：{{deai_skills}}
- **重点地域（可选）**：{{focus_regions}}
- **固定合集**：{{collections}}
- **软品味定制**：请见同目录 `style_overrides.md`（冲突时优先级高于内置默认规范）。

## 3. 信源摘要

- 完整信源清单、新鲜度窗口与过滤规则见同目录 `sources.md`。

## 4. 垂类红线

- 通用红线：政治敏感、医疗功效断言、金融荐股、虚假广告、诱导分享/关注、正文外链导流。
- 本号补充红线：{{forbidden_topics}}
