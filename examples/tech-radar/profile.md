---
account_id: tech-radar
name: Tech Radar Demo
description: 面向泛科技读者与独立开发者的脱敏示例公众号（贴图 + 长图文）
positioning: 科技与独立开发信息差（熟悉入口 + 陌生增量）
audience: 对科技、AI、开源软件与效率工具感兴趣的泛科技读者与独立开发者
persona: 懂技术的务实朋友：讲清楚谁做了什么、带来什么变化与代价
forbidden_topics: 纯融资通稿、加密行情喊单、医疗功效断言、金融荐股、外链导流
content_modes: [tietu, article]
default_mode: tietu
schedule_mode: shifts
shifts:
  morning:
    label: 上午班 08:00
    batch_size: 2
  evening:
    label: 晚班 18:30
    batch_size: 2
image_policy: server_generate
deai_skills: [humanizer-zh, shuorenhua, de-ai-writing, humanizer-chinese]
focus_regions: []
workflow_targets: [muse, gemini, local_agent]
tietu:
  title_max_len: 20
  content_min_len: 50
  content_max_len: 600
  min_paragraphs: 3
  require_hashtags: true
  max_images: 3
article:
  title_max_len: 64
  digest_max_len: 120
  max_images: 20
collections: [AI实战, 开源精选]
---

# 公众号清单：Tech Radar Demo

> 脱敏示例账号（仅用于演示多号隔离与预设配置，不包含真实凭证或历史数据）。
