from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from ai_radar_mcp.collectors import (
    fetch_all_sources,
    fetch_company_blogs,
    fetch_github_trending,
    fetch_huggingface_papers,
    fetch_wechat_candidates,
    fetch_x_signals,
)


async def main() -> None:
    outputs = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "tools": {},
    }

    calls = [
        ("fetch_x_signals", fetch_x_signals(accounts=["OpenAI", "AnthropicAI"], limit=5, mark_seen=False)),
        ("fetch_company_blogs", fetch_company_blogs(limit_per_source=2, mark_seen=False)),
        ("fetch_huggingface_papers", fetch_huggingface_papers(limit=8, mark_seen=False)),
        ("fetch_github_trending", fetch_github_trending(limit=8, mark_seen=False)),
        (
            "fetch_wechat_candidates",
            fetch_wechat_candidates(source_file="data/wechat_candidates.example.json", limit=5, mark_seen=False),
        ),
    ]

    for name, call in calls:
        result = await call
        outputs["tools"][name] = result.to_dict()

    outputs["tools"]["fetch_all_sources"] = await fetch_all_sources(
        include_x=True,
        include_wechat=True,
        limit_per_source=5,
        mark_seen=False,
    )

    output_path = Path("data/latest_tool_outputs.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output_path)


if __name__ == "__main__":
    asyncio.run(main())
