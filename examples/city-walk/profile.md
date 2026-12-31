---
account_id: city-walk
name: City Walk Demo
description: 面向周末出游与实用生活经验的脱敏示例公众号（周更长文 + 贴图）
positioning: 实用接地气的出行与生活方式号
audience: 喜欢周末出游、短途自驾与地方风物的普通读者
persona: 懂生活、爱出门、愿意分享实用经验的同行朋友
forbidden_topics: 医疗诊断/偏方、无依据攻略、野景点与未开放路线、未授权搬运图
content_modes: [tietu, article]
default_mode: article
schedule_mode: weekly
shifts: {}
image_policy: manual_photo
deai_skills: [humanizer-zh, shuorenhua]
focus_regions: [你的目标城市]
workflow_targets: [muse, local_agent]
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
collections: []
---

# 公众号清单：City Walk Demo

> 脱敏示例账号（仅用于演示多号隔离、周更模式与 `focus_regions` 参数化）。
