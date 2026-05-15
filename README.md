# AI Radar MCP Server

`ai-radar-mcp` 是一个用于“AI 研发提效每日雷达”的 MCP Server。它负责信息源采集、结构化返回和每日增量去重；摘要、日报生成和发布由上层 Agent 处理。

## Quickstart

```bash
conda env create -f environment.yml
conda activate ai-radar-mcp
pip install -e .
```

复制项目级 Codex MCP 配置，并把其中的绝对路径和 token 改成你的本机配置：

```bash
mkdir -p .codex
cp .codex/config.example.toml .codex/config.toml
```

Claude Code 使用项目根目录的 `.mcp.json`。复制示例文件，并把其中的绝对路径和 token 改成你的本机配置：

```bash
cp .mcp.json.example .mcp.json
```

Claude Code 配置完成后，在项目根目录启动 Claude Code，它会读取 `.mcp.json` 并自动拉起 `ai-radar` MCP server。

最小可运行配置不需要 X token；公司博客、Hugging Face Papers、GitHub Trending、已配置的 WeChat2RSS feed 都可以直接拉取。X 需要在 `.codex/config.toml` 或环境变量里设置：

```bash
X_BEARER_TOKEN=...
```

如果使用 Claude Code，则把 `X_BEARER_TOKEN` 写到 `.mcp.json` 的 `env` 里。

启动 MCP Server：

```bash
ai-radar-mcp
```

本地快速验证采集，不消耗增量状态：

```bash
conda run -n ai-radar-mcp python scripts/dump_tool_outputs.py
```

输出会写到 `data/latest_tool_outputs.json`，该文件默认不提交。

## Tools

- `fetch_x_signals`: 拉取指定 X 账号动态。需要 `X_BEARER_TOKEN`。
- `fetch_company_blogs`: 拉取公司和机构博客更新。优先尝试 RSS/Atom，失败后解析 HTML 列表页。
- `fetch_huggingface_papers`: 拉取 Hugging Face Papers Daily 和 Trending。
- `fetch_github_trending`: 拉取 GitHub Trending，支持 `language` 和 `since`。
- `fetch_wechat_candidates`: 拉取微信公众号候选文章，支持外部 JSON、RSS/Atom feed、自己公众号官方 API。
- `fetch_all_sources`: 一次性拉取所有已配置来源，并合并为统一结果。
- `get_seen_stats`: 查看每日增量去重状态。
- `reset_seen_state`: 清空每日增量去重状态，可按 `source_type` 清空。

## Result Shape

所有单源 tool 返回：

```json
{
  "ok": true,
  "source_type": "company_blog",
  "items": [
    {
      "id": "stable-id",
      "source_type": "company_blog",
      "source_name": "OpenAI",
      "title": "Article title",
      "url": "https://example.com/article",
      "published_at": "2026-05-14T00:00:00Z",
      "summary": "Optional summary",
      "authors": [],
      "tags": [],
      "raw": {},
      "is_new": true
    }
  ],
  "errors": [],
  "meta": {}
}
```

当某个来源失败时，server 会尽量返回其他成功来源的数据，并在 `errors` 中记录：

```json
{
  "source_type": "x",
  "source_name": "@OpenAI",
  "message": "error detail",
  "retryable": true
}
```

## Date Window

支持 `start_date` 和 `end_date`，可传 `YYYY-MM-DD` 或 ISO datetime，例如：

```json
{
  "start_date": "2026-05-14",
  "end_date": "2026-05-14"
}
```

没有发布时间的 HTML/Trending 条目会保留，因为源页面未稳定暴露发布时间。

## Daily Incremental Mode

所有采集 tool 都支持每日增量参数：

- `only_new`: 默认 `true`。只返回 SQLite 状态库中没有见过的 item。
- `mark_seen`: 默认 `true`。把本次抓到的 item 写入 seen 状态库。
- `state_path`: 可选。覆盖状态库路径。

默认状态库路径：

```bash
data/seen_items.sqlite
```

也可以用环境变量指定：

```bash
AI_RADAR_STATE_DB=/path/to/seen_items.sqlite
```

定时 Agent 推荐直接调用：

```json
{
  "tool": "fetch_all_sources",
  "arguments": {
    "limit_per_source": 30,
    "only_new": true,
    "mark_seen": true
  }
}
```

这样第一次运行会返回当前窗口内所有未见过内容，并写入状态库；第二次运行只会返回新增内容。调试时不要消耗增量，可以传：

```json
{
  "only_new": false,
  "mark_seen": false
}
```

维护状态：

```json
{
  "tool": "get_seen_stats",
  "arguments": {}
}
```

```json
{
  "tool": "reset_seen_state",
  "arguments": {
    "source_type": "github_trending"
  }
}
```

## Local Run

创建单独 conda 环境并安装：

```bash
conda create -y -n ai-radar-mcp python=3.12
conda activate ai-radar-mcp
pip install -e .
```

也可以使用 `environment.yml`：

```bash
conda env create -f environment.yml
conda activate ai-radar-mcp
```

通过 stdio 启动 MCP Server：

```bash
ai-radar-mcp
```

也可以直接运行模块：

```bash
python -m ai_radar_mcp.server
```

## MCP Client Config

项目级 Codex 配置示例见 `.codex/config.example.toml`。复制为 `.codex/config.toml` 后填入本机绝对路径和 token。`.codex/config.toml` 默认被 `.gitignore` 忽略，避免提交密钥。

```bash
mkdir -p .codex
cp .codex/config.example.toml .codex/config.toml
```

Claude Code 配置示例见 `.mcp.json.example`。复制为 `.mcp.json` 后填入本机绝对路径和 token。`.mcp.json` 默认被 `.gitignore` 忽略。

```bash
cp .mcp.json.example .mcp.json
```

通用 MCP client JSON 配置示例：

```json
{
  "mcpServers": {
    "ai-radar": {
      "command": "conda",
      "args": ["run", "-n", "ai-radar-mcp", "ai-radar-mcp"],
      "env": {
        "X_BEARER_TOKEN": "...",
        "X_API_BASE_URL": "https://api.x.com/2",
        "AI_RADAR_SOURCE_FILE": "/absolute/path/to/ai-research/config/sources.json",
        "WECHAT_SOURCE_FILE": "/absolute/path/to/ai-research/data/wechat_candidates.json",
        "AI_RADAR_STATE_DB": "/absolute/path/to/ai-research/data/seen_items.sqlite"
      }
    }
  }
}
```

如果必须按题目中的 Node 形态接入，需要额外写一个 Node 包装器；当前实现是原生 Python MCP Server。

## Source Config

默认配置在 `config/sources.json`。可以通过 tool 参数 `config_path` 覆盖，也可以通过环境变量 `AI_RADAR_SOURCE_FILE` 指定。

微信公众号候选文件格式见 `data/wechat_candidates.example.json`。生产环境通常由外部服务、人工清单、RSSHub、企业微信机器人、知识库导出或内部爬虫生成该文件。

微信公众号 RSS 源配置在 `wechat_feeds`：

```json
{
  "wechat_feeds": [
    {
      "account": "机器之心",
      "feed_url": "https://your-rsshub.example/wechat/mp/msgalbum/..."
    }
  ]
}
```

示例文件见 `data/wechat_sources.example.json`。

## X And WeChat Collection Practice

### X

X 动态使用官方 X API v2：

1. 在 X Developer Portal 创建 Project/App。
2. 获取 Bearer Token。
3. 配置环境变量：

```bash
X_BEARER_TOKEN=...
X_API_BASE_URL=https://api.x.com/2
```

`fetch_x_signals` 会先调用 `GET /2/users/by/username/:username` 把用户名解析成 user id，再调用 `GET /2/users/:id/tweets` 拉取时间窗口内的 posts。Bearer Token 未配置时，tool 返回结构化错误，不会中断其他来源。

### WeChat

微信公众号没有官方接口可以任意拉取别人的公众号文章列表。可行实践分三类：

1. 外部候选文件：由人工、内部爬虫、知识库、企业微信机器人或第三方服务生成 `data/wechat_candidates.json`，MCP 只负责读取和去重。
2. RSS/Atom feed：用 RSSHub、WeWeRSS、Wechat2RSS、WeChat RSS 等服务把公众号转成 feed，然后在 `wechat_feeds` 配置 `account + feed_url`。
3. 自己管理的公众号官方 API：配置 `WECHAT_APP_ID` 和 `WECHAT_APP_SECRET` 后，MCP 会调用微信官方 `stable_token` 和 `freepublish/batchget` 获取已发布图文列表。这个方式只适合你有权限的公众号，不适合任意外部账号。

官方 API 环境变量：

```bash
WECHAT_APP_ID=...
WECHAT_APP_SECRET=...
WECHAT_OFFICIAL_ACCOUNT_NAME=你的公众号名称
```

实际生产建议：外部 AI 资讯公众号用 RSS/候选文件；自己运营的公众号用官方 API。

## Token And External Inputs

- X: 必须提供 `X_BEARER_TOKEN`，使用 X API v2；`X_API_BASE_URL` 默认是 `https://api.x.com/2`。
- WeChat: 外部账号建议配置 `WECHAT_SOURCE_FILE` 或 `wechat_feeds`；自己公众号可配置 `WECHAT_APP_ID` / `WECHAT_APP_SECRET` 调官方 API。
- 公司博客、Hugging Face Papers、GitHub Trending: 不需要 token，但依赖目标站点可访问；目标 HTML 变更时可能需要调整解析器。

## Example Tool Arguments

```json
{
  "start_date": "2026-05-14",
  "end_date": "2026-05-14",
  "limit_per_source": 20
}
```

```json
{
  "language": "python",
  "since": "daily",
  "limit": 25
}
```
