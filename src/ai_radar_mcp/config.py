from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


DEFAULT_X_ACCOUNTS = [
    "OpenAI",
    "AnthropicAI",
    "claudeai",
    "GoogleDeepMind",
    "GoogleAI",
    "GeminiApp",
    "GitHub",
    "githubnext",
    "Microsoft",
    "MSFTResearch",
    "MistralAI",
    "AIatMeta",
    "huggingface",
]

DEFAULT_BLOGS = [
    {"name": "OpenAI", "url": "https://openai.com/news/", "rss_url": "https://openai.com/news/rss.xml"},
    {"name": "Google DeepMind", "url": "https://deepmind.google/blog/"},
    {"name": "Anthropic", "url": "https://www.anthropic.com/news"},
    {"name": "Meta AI", "url": "https://ai.meta.com/blog/"},
    {"name": "NVIDIA", "url": "https://developer.nvidia.com/blog/"},
    {"name": "Mistral", "url": "https://mistral.ai/news/"},
    {"name": "BAIR Blog", "url": "https://bair.berkeley.edu/blog/"},
    {"name": "Hugging Face Community Blog", "url": "https://huggingface.co/blog"},
]

DEFAULT_WECHAT_ACCOUNTS = [
    "新智元",
    "机器之心",
    "量子位",
    "智猩猩AI",
    "Datawhale",
    "PaperAgent",
    "CodeWisdom",
    "PaperWeekly",
    "InfoQ",
    "阿里云",
    "火山引擎",
    "豆包",
    "DeepSeek",
    "昆仑万维集团",
    "稿定设计",
    "腾讯元宝",
    "腾讯研究院",
    "商汤科技SenseTime",
    "硅基智能",
    "AIPPT",
    "LiblibAl",
    "QQ浏览器",
    "腾讯混元",
    "智源社区",
    "扣子Coze",
    "魔搭ModelScope社区",
    "通义大模型",
    "通义千问Qwen",
    "MiniMax稀宇科技",
    "胡渊鸣 Ethan",
    "数字生命卡兹克",
    "AGI Hunt",
    "卡尔的AI沃茨",
    "赛博禅心",
    "AI产品黄叔",
    "网罗灯下黑",
    "苍何",
    "饼干哥哥AGI",
    "刘聪NLP",
    "AI产品阿颖",
    "01Founder",
    "AI故事计划",
    "十字路口Crossing",
    "沃垠AI",
    "阿伦AI学习笔记",
    "胡说成理",
    "云中江树",
    "秋芝2046",
    "AI产品银海",
    "哥飞",
    "探索AGI",
]


def default_config() -> Dict[str, Any]:
    return {
        "x_accounts": DEFAULT_X_ACCOUNTS,
        "company_blogs": DEFAULT_BLOGS,
        "wechat_accounts": DEFAULT_WECHAT_ACCOUNTS,
        "wechat_feeds": [],
        "github_trending": {"url": "https://github.com/trending"},
        "huggingface_papers": {
            "daily_url": "https://huggingface.co/papers",
            "trending_url": "https://huggingface.co/papers/trending",
        },
    }


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    path = config_path or os.getenv("AI_RADAR_SOURCE_FILE") or "config/sources.json"
    candidate = Path(path).expanduser()
    if not candidate.exists():
        return default_config()

    with candidate.open("r", encoding="utf-8") as fp:
        data = json.load(fp)

    merged = default_config()
    for key, value in data.items():
        merged[key] = value
    return merged


def normalize_names(values: Optional[Iterable[str]], fallback: List[str]) -> List[str]:
    if not values:
        return fallback
    return [value.lstrip("@").strip() for value in values if value and value.strip()]
