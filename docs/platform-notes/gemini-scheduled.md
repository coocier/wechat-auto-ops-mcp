# 踩坑笔记：Gemini 网页/手机端定时任务

> 本文是纯实测经验记录。**本仓库不为 Gemini 网页定时任务提供代码适配或远程 HTTP 服务**。
> 如需翻看重构前自带的 HTTP + OAuth 2.1 与 Nginx 反代代码，可在本地仓库切到历史标签：`git show v1.0-multi-platform`。

## 怎么自建这条流水线

Gemini 网页/手机端定时任务跑在纯云端隔离沙盒里，既不能启动本地进程，也不能直接读取你电脑磁盘上的图片。要让它调用本仓库的核心能力，需要你自己在外层补齐 3 件事：

1. 一台带固定公网 IP 的云服务器，并把该 IP 加入微信公众号 IP 白名单。
2. 在核心 `MCPDispatcher` 外面自己套一层公网 HTTPS 服务（Streamable HTTP + OAuth 2.1 鉴权，并把不同公众号拆成独立锁死端点，避免定时任务串号）。
3. 解决生图与传图通道（不能让大模型直接传大图 Base64）。

## 实测必踩的坑

1. **`Transfer-Encoding: chunked` 导致请求超时**
   - 通过 Nginx 反代（尤其配置了 `proxy_request_buffering off`）时，Gemini 自定义 MCP 连接器发送的部分 `POST /mcp` 请求不会带 `Content-Length`，而是使用 `Transfer-Encoding: chunked`。
   - 如果你自己用 Python `BaseHTTPRequestHandler` 写了 HTTP 包装层且只读 `Content-Length`，会把请求体读空，直接导致连接超时（`DEADLINE_EXCEEDED`）和后续 keep-alive 连接报 `Bad request syntax`。
   - 必须完整实现 chunked 解码（含 chunk extension、大小上限、trailer 和 CRLF 消费）。
2. **大图 Base64 在对话参数里被截断**
   - 纯云端沙盒里把生成好的封面图转成 Base64 塞进 MCP 工具参数，很容易超过上下文或参数长度上限，服务端拿到的是一段损坏字符串。
   - 实测可行替代只有两条：要么让服务端自己调 `generate_image` 返回短句柄 `asset://`（消耗独立生图 API 额度），要么先把图传到公网图床/云盘再传 `https://` 直链。
3. **Google Drive 分享链接拉回 HTML 登录页**
   - 为了复用 Gemini 会员额度把图放进 Google Drive 时，如果文件权限没设为「知道链接的任何人可查看」，服务端下载拿到的是 Google 登录页 HTML 而不是图片字节，微信素材上传必失败。

## 平台瓶颈与维护成本

- 必须长期维护公网域名、HTTPS 证书、Nginx/Caddy 反代、OAuth 2.1 授权与口令轮换。
- 需要额外维护生图通道（API 额度或图床权限）。
- 出问题时排查链路长：Gemini 沙盒 → HTTPS 反代 → OAuth → HTTP MCP → 生图/图床 → 微信接口。

## 结论

跑得通，但整套运维复杂度远高于 [Muse + `ssh_bridge`](../../pipelines/muse/README.md)。因此本仓库不再维护这条适配代码，仅保留以上坑点供自行搭建时避雷。
