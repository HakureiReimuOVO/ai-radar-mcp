from __future__ import annotations

from typing import List, Optional

from mcp.server.fastmcp import FastMCP

from . import collectors

mcp = FastMCP("ai-radar")


@mcp.tool()
async def fetch_x_signals(
    accounts: Optional[List[str]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 50,
    config_path: Optional[str] = None,
) -> dict:
    """Fetch X posts for configured AI accounts within an optional date window."""
    return (
        await collectors.fetch_x_signals(
            accounts=accounts,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            config_path=config_path,
        )
    ).to_dict()


@mcp.tool()
async def fetch_company_blogs(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit_per_source: int = 10,
    config_path: Optional[str] = None,
) -> dict:
    """Fetch company and institution blog updates, preferring RSS and falling back to HTML parsing."""
    return (
        await collectors.fetch_company_blogs(
            start_date=start_date,
            end_date=end_date,
            limit_per_source=limit_per_source,
            config_path=config_path,
        )
    ).to_dict()


@mcp.tool()
async def fetch_huggingface_papers(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 30,
    config_path: Optional[str] = None,
) -> dict:
    """Fetch Hugging Face Papers daily and trending pages."""
    return (
        await collectors.fetch_huggingface_papers(
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            config_path=config_path,
        )
    ).to_dict()


@mcp.tool()
async def fetch_github_trending(
    language: Optional[str] = None,
    since: str = "daily",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 25,
) -> dict:
    """Fetch repositories from GitHub Trending."""
    return (
        await collectors.fetch_github_trending(
            language=language,
            since=since,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    ).to_dict()


@mcp.tool()
async def fetch_wechat_candidates(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 100,
    source_file: Optional[str] = None,
    accounts: Optional[List[str]] = None,
    config_path: Optional[str] = None,
) -> dict:
    """Load WeChat candidate articles from an external JSON file and filter them."""
    return (
        await collectors.fetch_wechat_candidates(
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            source_file=source_file,
            accounts=accounts,
            config_path=config_path,
        )
    ).to_dict()


@mcp.tool()
async def fetch_all_sources(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    config_path: Optional[str] = None,
    include_x: bool = True,
    include_wechat: bool = True,
    limit_per_source: int = 30,
) -> dict:
    """Fetch every configured source and return a unified result payload."""
    return await collectors.fetch_all_sources(
        start_date=start_date,
        end_date=end_date,
        config_path=config_path,
        include_x=include_x,
        include_wechat=include_wechat,
        limit_per_source=limit_per_source,
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
