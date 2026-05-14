# AI Radar MCP Server

`ai-radar-mcp` 是一个用于“AI 研发提效每日雷达”的 MCP Server。它只负责信息源采集，返回统一结构化结果；摘要、去重、日报生成和发布由上层 Agent 处理。

## Tools

- `fetch_x_signals`: 拉取指定 X 账号动态。需要 `X_BEARER_TOKEN`。
- `fetch_company_blogs`: 拉取公司和机构博客更新。优先尝试 RSS/Atom，失败后解析 HTML 列表页。
- `fetch_huggingface_papers`: 拉取 Hugging Face Papers Daily 和 Trending。
- `fetch_github_trending`: 拉取 GitHub Trending，支持 `language` 和 `since`。
- `fetch_wechat_candidates`: 从外部 JSON 候选文件读取微信公众号文章。
- `fetch_all_sources`: 一次性拉取所有已配置来源，并合并为统一结果。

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
      "raw": {}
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

Python 版本配置示例：

```json
{
  "mcpServers": {
    "ai-radar": {
      "command": "conda",
      "args": ["run", "-n", "ai-radar-mcp", "ai-radar-mcp"],
      "env": {
        "X_BEARER_TOKEN": "...",
        "AI_RADAR_SOURCE_FILE": "/Users/qidanqian/GitHub/ai-research/config/sources.json",
        "WECHAT_SOURCE_FILE": "/Users/qidanqian/GitHub/ai-research/data/wechat_candidates.json"
      }
    }
  }
}
```

如果必须按题目中的 Node 形态接入，需要额外写一个 Node 包装器；当前实现是原生 Python MCP Server。

## Source Config

默认配置在 `config/sources.json`。可以通过 tool 参数 `config_path` 覆盖，也可以通过环境变量 `AI_RADAR_SOURCE_FILE` 指定。

微信公众号候选文件格式见 `data/wechat_candidates.example.json`。生产环境通常由外部服务、人工清单、RSSHub、企业微信机器人、知识库导出或内部爬虫生成该文件。

## Token And External Inputs

- X: 必须提供 `X_BEARER_TOKEN`，使用 X API v2。
- WeChat: 必须提供 `WECHAT_SOURCE_FILE` 或 tool 参数 `source_file`。本 server 不直接抓取微信公众平台。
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
