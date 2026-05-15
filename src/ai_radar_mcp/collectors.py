from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urljoin, urlparse

import feedparser
import httpx
from bs4 import BeautifulSoup

from .config import DEFAULT_X_ACCOUNTS, DEFAULT_WECHAT_ACCOUNTS, load_config, normalize_names
from .models import FetchResult, RadarItem, SourceError
from .state import apply_incremental_state
from .timeutils import in_window, parse_window, to_iso

USER_AGENT = "ai-radar-mcp/0.1 (+https://modelcontextprotocol.io)"
DEFAULT_TIMEOUT = 20.0


def stable_id(*parts: str) -> str:
    payload = "|".join(part for part in parts if part)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def clean_text(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def clean_html(value: Optional[str], limit: int = 500) -> str:
    text = BeautifulSoup(value or "", "html.parser").get_text(" ", strip=True)
    return clean_text(text)[:limit]


def _headers(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/rss+xml,application/atom+xml"}
    if extra:
        headers.update(extra)
    return headers


async def _get_text(client: httpx.AsyncClient, url: str, headers: Optional[Dict[str, str]] = None) -> str:
    response = await client.get(url, headers=_headers(headers), follow_redirects=True)
    response.raise_for_status()
    return response.text


def _feed_entry_time(entry: Any) -> Optional[str]:
    parsed = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if parsed:
        return datetime(*parsed[:6], tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    return entry.get("published") or entry.get("updated")


def _items_from_feed(feed_url: str, source_name: str, source_type: str, feed: Any) -> List[RadarItem]:
    items: List[RadarItem] = []
    for entry in feed.entries:
        url = entry.get("link") or feed_url
        title = clean_text(entry.get("title")) or url
        published_at = _feed_entry_time(entry)
        summary = clean_html(entry.get("summary") or entry.get("description"))
        authors = []
        if entry.get("author"):
            authors.append(clean_text(entry.get("author")))
        tags = [clean_text(tag.get("term")) for tag in entry.get("tags", []) if tag.get("term")]
        items.append(
            RadarItem(
                id=stable_id(source_type, source_name, url, title),
                source_type=source_type,
                source_name=source_name,
                title=title,
                url=url,
                published_at=published_at,
                summary=summary or None,
                authors=authors,
                tags=tags,
                raw={"feed_url": feed_url},
            )
        )
    return items


def _items_from_wechat_feed(feed_url: str, account: str, feed: Any) -> List[RadarItem]:
    items: List[RadarItem] = []
    for entry in feed.entries:
        url = entry.get("link") or feed_url
        title = clean_text(entry.get("title")) or url
        published_at = _feed_entry_time(entry)
        summary = clean_html(entry.get("summary") or entry.get("description"))
        items.append(
            RadarItem(
                id=stable_id("wechat", account, url, title),
                source_type="wechat",
                source_name=account,
                title=title,
                url=url,
                published_at=published_at,
                summary=summary or None,
                authors=[clean_text(entry.get("author"))] if entry.get("author") else [],
                raw={"feed_url": feed_url, "collector": "rss"},
            )
        )
    return items


def _discover_feed_urls(base_url: str, html: str) -> List[str]:
    soup = BeautifulSoup(html, "html.parser")
    urls: List[str] = []
    for link in soup.find_all("link"):
        rel = " ".join(link.get("rel", [])).lower()
        link_type = (link.get("type") or "").lower()
        href = link.get("href")
        if href and ("alternate" in rel or "rss" in link_type or "atom" in link_type):
            urls.append(urljoin(base_url, href))

    common = ["feed", "rss", "rss.xml", "atom.xml", "feed.xml"]
    urls.extend(urljoin(base_url.rstrip("/") + "/", item) for item in common)
    seen = set()
    return [url for url in urls if not (url in seen or seen.add(url))]


def _items_from_html_page(url: str, source_name: str, html: str, limit: int) -> List[RadarItem]:
    soup = BeautifulSoup(html, "html.parser")
    candidates: List[Tuple[str, str, Optional[str], Optional[str]]] = []
    base_path = urlparse(url).path.rstrip("/")
    bad_titles = {
        "featured",
        "learn more",
        "read more",
        "next",
        "previous",
        "skip to main content",
        "skip to footer",
        "research",
        "news",
        "blog",
        "try claude",
        "get llama",
        "try meta ai",
        "详细了解",
    }

    for anchor in soup.find_all("a", href=True):
        title = clean_text(anchor.get_text(" ", strip=True))
        if not title or title.lower() in bad_titles or len(title) < 10:
            continue
        href = urljoin(url, anchor["href"])
        parsed = urlparse(href)
        if parsed.fragment or parsed.query or href.rstrip("/") == url.rstrip("/"):
            continue
        path = parsed.path.rstrip("/")
        if path == base_path or not path.startswith(base_path + "/"):
            continue
        slug = path.rsplit("/", 1)[-1]
        if not slug or slug in {"page", "tag", "category"}:
            continue
        if re.fullmatch(r"\d+", title) or title.lower().startswith(("skip ", "view all")):
            continue
        title = _normalize_html_title(title)
        if len(title) < 10 or title.lower() in bad_titles:
            continue
        article = anchor.find_parent(["article", "li", "div"]) or anchor
        time_tag = article.find("time")
        published_at = time_tag.get("datetime") if time_tag and time_tag.get("datetime") else None
        if not published_at:
            match = re.search(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+\d{4}\b", article.get_text(" ", strip=True))
            published_at = match.group(0) if match else None
        summary = clean_text(article.get_text(" ", strip=True))[:500]
        candidates.append((title, href, published_at, summary[:500] or None))

    deduped: List[RadarItem] = []
    seen = set()
    for title, href, published_at, summary in candidates:
        key = (title, href)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(
            RadarItem(
                id=stable_id("company_blog", source_name, href, title),
                source_type="company_blog",
                source_name=source_name,
                title=title,
                url=href,
                published_at=published_at,
                summary=summary,
                raw={"parser": "html"},
            )
        )
        if len(deduped) >= limit:
            break
    return deduped


def _normalize_html_title(title: str) -> str:
    title = clean_text(title)
    leading_date = r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+\d{4}\s+"
    title = re.sub(leading_date, "", title)
    title = re.sub(r"^(?:Product|Announcements|Research|Company|Engineering)\s+", "", title, flags=re.IGNORECASE)
    title = re.sub(leading_date, "", title)
    title = re.sub(r"^(?:Product|Announcements|Research|Company|Engineering)\s+", "", title, flags=re.IGNORECASE)

    category_date = r"\s+(?:Product|Announcements|Research|Company|Engineering)\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+\d{4}\b.*$"
    title = re.sub(category_date, "", title, flags=re.IGNORECASE)
    title = re.split(r"\s+(?:Today|The company|This post|In this post),?\s+", title, maxsplit=1)[0]
    return clean_text(title)


def _filter(items: Sequence[RadarItem], start_date: Optional[str], end_date: Optional[str], limit: int) -> List[RadarItem]:
    start, end = parse_window(start_date, end_date)
    filtered = [item for item in items if in_window(item.published_at, start, end)]
    return filtered[:limit]


def _with_incremental_state(
    result: FetchResult,
    *,
    only_new: bool,
    mark_seen: bool,
    state_path: Optional[str],
) -> FetchResult:
    if not only_new and not mark_seen:
        return result
    result.items, incremental_meta = apply_incremental_state(
        result.items,
        only_new=only_new,
        mark_seen=mark_seen,
        state_path=state_path,
    )
    result.meta.update(incremental_meta)
    return result


async def fetch_x_signals(
    accounts: Optional[Iterable[str]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 50,
    config_path: Optional[str] = None,
    only_new: bool = False,
    mark_seen: bool = False,
    state_path: Optional[str] = None,
) -> FetchResult:
    config = load_config(config_path)
    account_names = normalize_names(accounts, config.get("x_accounts") or DEFAULT_X_ACCOUNTS)
    token = os.getenv("X_BEARER_TOKEN")
    if not token:
        return FetchResult(
            ok=False,
            source_type="x",
            errors=[
                SourceError(
                    source_type="x",
                    source_name="X API",
                    message="X_BEARER_TOKEN is not set. X collection requires Twitter/X API v2 bearer token.",
                    retryable=False,
                )
            ],
            meta={"accounts": account_names},
        )

    start, end = parse_window(start_date, end_date)
    params: Dict[str, Any] = {
        "tweet.fields": "created_at,author_id,public_metrics,entities,lang",
        "max_results": min(max(limit, 5), 100),
        "exclude": "retweets,replies",
    }
    if start:
        params["start_time"] = to_iso(start)
    if end:
        params["end_time"] = to_iso(end)

    items: List[RadarItem] = []
    errors: List[SourceError] = []
    auth_headers = {"Authorization": f"Bearer {token}"}
    api_base = os.getenv("X_API_BASE_URL", "https://api.x.com/2").rstrip("/")
    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        for account in account_names:
            try:
                user_resp = await client.get(
                    f"{api_base}/users/by/username/{account}",
                    headers=_headers(auth_headers),
                    params={"user.fields": "username,name"},
                )
                user_resp.raise_for_status()
                user_data = user_resp.json()["data"]
                tweets_resp = await client.get(
                    f"{api_base}/users/{user_data['id']}/tweets",
                    headers=_headers(auth_headers),
                    params=params,
                )
                tweets_resp.raise_for_status()
                payload = tweets_resp.json()
                for tweet in payload.get("data", []):
                    tweet_url = f"https://x.com/{account}/status/{tweet['id']}"
                    text = clean_text(tweet.get("text"))
                    items.append(
                        RadarItem(
                            id=f"x:{tweet['id']}",
                            source_type="x",
                            source_name=f"@{account}",
                            title=text[:120] or tweet_url,
                            url=tweet_url,
                            published_at=tweet.get("created_at"),
                            summary=text,
                            raw=tweet,
                        )
                    )
            except Exception as exc:  # noqa: BLE001 - per-source degradation is intentional.
                errors.append(SourceError("x", f"@{account}", str(exc)))

    return _with_incremental_state(
        FetchResult(ok=not errors or bool(items), source_type="x", items=items[:limit], errors=errors, meta={"accounts": account_names}),
        only_new=only_new,
        mark_seen=mark_seen,
        state_path=state_path,
    )


async def fetch_company_blogs(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit_per_source: int = 10,
    config_path: Optional[str] = None,
    only_new: bool = False,
    mark_seen: bool = False,
    state_path: Optional[str] = None,
) -> FetchResult:
    config = load_config(config_path)
    blogs = config.get("company_blogs", [])
    items: List[RadarItem] = []
    errors: List[SourceError] = []

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        for blog in blogs:
            name = blog["name"]
            url = blog["url"]
            try:
                feed_items: List[RadarItem] = []
                html: Optional[str] = None
                feed_urls = [blog["rss_url"]] if blog.get("rss_url") else []
                if not feed_urls:
                    html = await _get_text(client, url)
                    feed_urls = _discover_feed_urls(url, html)
                for feed_url in feed_urls:
                    try:
                        feed_text = await _get_text(client, feed_url)
                        feed = feedparser.parse(feed_text)
                        if feed.entries:
                            feed_items = _items_from_feed(feed_url, name, "company_blog", feed)
                            break
                    except Exception:
                        continue

                if not feed_items and html is None:
                    html = await _get_text(client, url)
                parsed = feed_items or _items_from_html_page(url, name, html or "", limit_per_source)
                items.extend(_filter(parsed, start_date, end_date, limit_per_source))
            except Exception as exc:  # noqa: BLE001
                errors.append(SourceError("company_blog", name, str(exc)))

    return _with_incremental_state(
        FetchResult(ok=not errors or bool(items), source_type="company_blog", items=items, errors=errors, meta={"source_count": len(blogs)}),
        only_new=only_new,
        mark_seen=mark_seen,
        state_path=state_path,
    )


def _parse_hf_papers(html: str, url: str, source_name: str, limit: int) -> List[RadarItem]:
    soup = BeautifulSoup(html, "html.parser")
    items: List[RadarItem] = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        if not href.startswith("/papers/"):
            continue
        if "#" in href or href.startswith("/papers/trending") or href.startswith("/papers/date/"):
            continue
        full_url = urljoin("https://huggingface.co", href)
        title = clean_text(anchor.get_text(" ", strip=True))
        if not title or title.lower() in {"papers", "daily papers"} or len(title) < 10 or re.fullmatch(r"[\d\s·authors]+", title):
            continue
        if full_url in seen:
            continue
        seen.add(full_url)
        items.append(
            RadarItem(
                id=stable_id("huggingface_papers", source_name, full_url),
                source_type="huggingface_papers",
                source_name=source_name,
                title=title,
                url=full_url,
                raw={"page_url": url},
            )
        )
        if len(items) >= limit:
            break
    return items


async def fetch_huggingface_papers(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 30,
    config_path: Optional[str] = None,
    only_new: bool = False,
    mark_seen: bool = False,
    state_path: Optional[str] = None,
) -> FetchResult:
    config = load_config(config_path)
    hf = config.get("huggingface_papers", {})
    urls = [("Daily", hf.get("daily_url", "https://huggingface.co/papers")), ("Trending", hf.get("trending_url", "https://huggingface.co/papers/trending"))]
    items: List[RadarItem] = []
    errors: List[SourceError] = []

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        for name, url in urls:
            try:
                html = await _get_text(client, url)
                parsed = _parse_hf_papers(html, url, name, limit)
                items.extend(_filter(parsed, start_date, end_date, limit))
            except Exception as exc:  # noqa: BLE001
                errors.append(SourceError("huggingface_papers", name, str(exc)))

    return _with_incremental_state(
        FetchResult(ok=not errors or bool(items), source_type="huggingface_papers", items=items[:limit], errors=errors),
        only_new=only_new,
        mark_seen=mark_seen,
        state_path=state_path,
    )


async def fetch_github_trending(
    language: Optional[str] = None,
    since: str = "daily",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 25,
    only_new: bool = False,
    mark_seen: bool = False,
    state_path: Optional[str] = None,
) -> FetchResult:
    path = f"https://github.com/trending/{language.strip()}" if language else "https://github.com/trending"
    params = {"since": since}
    items: List[RadarItem] = []
    errors: List[SourceError] = []

    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            html = await _get_text(client, path, {"Accept": "text/html"})
        soup = BeautifulSoup(html, "html.parser")
        for article in soup.select("article.Box-row"):
            title_anchor = article.select_one("h2 a")
            if not title_anchor:
                continue
            repo_path = clean_text(title_anchor.get_text(" ", strip=True)).replace(" / ", "/").replace(" ", "")
            repo_url = urljoin("https://github.com", title_anchor.get("href", ""))
            description_el = article.select_one("p")
            language_el = article.select_one("[itemprop='programmingLanguage']")
            stars_el = article.select_one("a[href$='/stargazers']")
            forks_el = article.select_one("a[href$='/forks']")
            stars_today_el = next((span for span in article.select("span") if "stars today" in clean_text(span.get_text()).lower()), None)
            summary = clean_text(description_el.get_text(" ", strip=True)) if description_el else None
            raw = {
                "language": clean_text(language_el.get_text()) if language_el else None,
                "stars": clean_text(stars_el.get_text()) if stars_el else None,
                "forks": clean_text(forks_el.get_text()) if forks_el else None,
                "stars_today": clean_text(stars_today_el.get_text()) if stars_today_el else None,
                "since": since,
            }
            items.append(
                RadarItem(
                    id=stable_id("github_trending", repo_url),
                    source_type="github_trending",
                    source_name="GitHub Trending",
                    title=repo_path,
                    url=repo_url,
                    summary=summary,
                    tags=[raw["language"]] if raw["language"] else [],
                    raw=raw,
                )
            )
            if len(items) >= limit:
                break
    except Exception as exc:  # noqa: BLE001
        errors.append(SourceError("github_trending", "GitHub Trending", str(exc)))

    return _with_incremental_state(
        FetchResult(ok=not errors or bool(items), source_type="github_trending", items=_filter(items, start_date, end_date, limit), errors=errors),
        only_new=only_new,
        mark_seen=mark_seen,
        state_path=state_path,
    )


def _load_wechat_candidates(path: Optional[str]) -> List[Dict[str, Any]]:
    candidate_path = path or os.getenv("WECHAT_SOURCE_FILE")
    if not candidate_path:
        return []
    file_path = Path(candidate_path).expanduser()
    if not file_path.exists():
        raise FileNotFoundError(f"WeChat candidate file not found: {file_path}")
    with file_path.open("r", encoding="utf-8") as fp:
        payload = json.load(fp)
    if isinstance(payload, dict):
        return payload.get("items", [])
    if isinstance(payload, list):
        return payload
    raise ValueError("WeChat candidate file must be a JSON array or an object with an 'items' array.")


def _load_wechat_feed_config(config: Dict[str, Any]) -> List[Dict[str, str]]:
    feeds = []
    for row in config.get("wechat_feeds", []) or []:
        account = clean_text(row.get("account") or row.get("source_name"))
        feed_url = clean_text(row.get("feed_url") or row.get("url"))
        if account and feed_url:
            feeds.append({"account": account, "feed_url": feed_url})
    return feeds


async def _fetch_wechat_rss_items(
    client: httpx.AsyncClient,
    feeds: Sequence[Dict[str, str]],
    allowed_accounts: set[str],
    limit: int,
) -> Tuple[List[RadarItem], List[SourceError]]:
    items: List[RadarItem] = []
    errors: List[SourceError] = []
    active_feeds = [row for row in feeds if not allowed_accounts or row["account"] in allowed_accounts]
    per_feed_limit = max(1, limit // max(len(active_feeds), 1))
    for row in active_feeds:
        account = row["account"]
        try:
            feed_text = await _get_text(client, row["feed_url"])
            feed = feedparser.parse(feed_text)
            if feed.bozo and not feed.entries:
                raise ValueError(str(feed.bozo_exception))
            items.extend(_items_from_wechat_feed(row["feed_url"], account, feed)[:per_feed_limit])
        except Exception as exc:  # noqa: BLE001
            errors.append(SourceError("wechat", account, f"RSS feed failed: {exc}"))
    return items, errors


async def _get_wechat_access_token(client: httpx.AsyncClient, app_id: str, app_secret: str) -> str:
    response = await client.post(
        "https://api.weixin.qq.com/cgi-bin/stable_token",
        json={"grant_type": "client_credential", "appid": app_id, "secret": app_secret},
        headers=_headers({"Accept": "application/json"}),
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("errcode"):
        raise RuntimeError(f"WeChat stable_token error {payload.get('errcode')}: {payload.get('errmsg')}")
    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"WeChat stable_token response missing access_token: {payload}")
    return token


async def _fetch_wechat_official_items(
    client: httpx.AsyncClient,
    limit: int,
) -> Tuple[List[RadarItem], List[SourceError]]:
    app_id = os.getenv("WECHAT_APP_ID")
    app_secret = os.getenv("WECHAT_APP_SECRET")
    account_name = os.getenv("WECHAT_OFFICIAL_ACCOUNT_NAME", "WeChat Official Account")
    if not app_id or not app_secret:
        return [], []

    try:
        token = await _get_wechat_access_token(client, app_id, app_secret)
        response = await client.post(
            f"https://api.weixin.qq.com/cgi-bin/freepublish/batchget?access_token={token}",
            json={"offset": 0, "count": min(max(limit, 1), 20), "no_content": 1},
            headers=_headers({"Accept": "application/json"}),
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("errcode"):
            raise RuntimeError(f"WeChat batchget error {payload.get('errcode')}: {payload.get('errmsg')}")

        items: List[RadarItem] = []
        for row in payload.get("item", []) or []:
            article_id = str(row.get("article_id") or row.get("publish_id") or "")
            content = row.get("content") or {}
            news_items = content.get("news_item") or row.get("news_item") or []
            for news in news_items:
                title = clean_text(news.get("title"))
                url = clean_text(news.get("url"))
                if not title or not url:
                    continue
                timestamp = news.get("update_time") or row.get("update_time") or news.get("create_time") or row.get("publish_time")
                published_at = None
                if timestamp:
                    try:
                        published_at = datetime.fromtimestamp(int(timestamp), tz=timezone.utc).isoformat().replace("+00:00", "Z")
                    except (TypeError, ValueError, OverflowError):
                        published_at = str(timestamp)
                items.append(
                    RadarItem(
                        id=stable_id("wechat", account_name, article_id, url, title),
                        source_type="wechat",
                        source_name=account_name,
                        title=title,
                        url=url,
                        published_at=published_at,
                        summary=clean_text(news.get("digest")) or None,
                        authors=[clean_text(news.get("author"))] if news.get("author") else [],
                        raw={"collector": "official_api", "article_id": article_id},
                    )
                )
        return items, []
    except Exception as exc:  # noqa: BLE001
        return [], [SourceError("wechat", account_name, f"WeChat official API failed: {exc}")]


async def fetch_wechat_candidates(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 100,
    source_file: Optional[str] = None,
    accounts: Optional[Iterable[str]] = None,
    config_path: Optional[str] = None,
    only_new: bool = False,
    mark_seen: bool = False,
    state_path: Optional[str] = None,
) -> FetchResult:
    config = load_config(config_path)
    allowed_accounts = set(normalize_names(accounts, config.get("wechat_accounts") or DEFAULT_WECHAT_ACCOUNTS))
    errors: List[SourceError] = []
    items: List[RadarItem] = []
    try:
        candidates = _load_wechat_candidates(source_file)
        for row in candidates:
            account = clean_text(row.get("account") or row.get("source_name") or "")
            if allowed_accounts and account and account not in allowed_accounts:
                continue
            title = clean_text(row.get("title"))
            url = clean_text(row.get("url"))
            if not title or not url:
                continue
            published_at = row.get("published_at") or row.get("publish_time") or row.get("date")
            items.append(
                RadarItem(
                    id=row.get("id") or stable_id("wechat", account, url, title),
                    source_type="wechat",
                    source_name=account or "WeChat",
                    title=title,
                    url=url,
                    published_at=published_at,
                    summary=clean_text(row.get("summary") or row.get("digest")) or None,
                    tags=row.get("tags") or [],
                    raw=row,
                )
            )
    except Exception as exc:  # noqa: BLE001
        errors.append(SourceError("wechat", "WeChat candidate file", str(exc), retryable=False))

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        rss_items, rss_errors = await _fetch_wechat_rss_items(client, _load_wechat_feed_config(config), allowed_accounts, limit)
        official_items, official_errors = await _fetch_wechat_official_items(client, limit)
        items.extend(rss_items)
        items.extend(official_items)
        errors.extend(rss_errors)
        errors.extend(official_errors)

    return _with_incremental_state(
        FetchResult(
            ok=not errors or bool(items),
            source_type="wechat",
            items=_filter(items, start_date, end_date, limit),
            errors=errors,
            meta={
                "source_file": source_file or os.getenv("WECHAT_SOURCE_FILE"),
                "configured_accounts": sorted(allowed_accounts),
                "feed_count": len(_load_wechat_feed_config(config)),
                "official_api_enabled": bool(os.getenv("WECHAT_APP_ID") and os.getenv("WECHAT_APP_SECRET")),
            },
        ),
        only_new=only_new,
        mark_seen=mark_seen,
        state_path=state_path,
    )


async def fetch_all_sources(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    config_path: Optional[str] = None,
    include_x: bool = True,
    include_wechat: bool = True,
    limit_per_source: int = 30,
    only_new: bool = False,
    mark_seen: bool = False,
    state_path: Optional[str] = None,
) -> Dict[str, Any]:
    results = [
        await fetch_company_blogs(start_date, end_date, min(limit_per_source, 20), config_path),
        await fetch_huggingface_papers(start_date, end_date, limit_per_source, config_path),
        await fetch_github_trending(start_date=start_date, end_date=end_date, limit=limit_per_source),
    ]
    if include_x:
        results.append(await fetch_x_signals(start_date=start_date, end_date=end_date, limit=limit_per_source, config_path=config_path))
    if include_wechat:
        results.append(await fetch_wechat_candidates(start_date=start_date, end_date=end_date, limit=limit_per_source, config_path=config_path))

    items = [item for result in results for item in result.items]
    incremental_meta: Dict[str, Any] = {}
    if only_new or mark_seen:
        items, incremental_meta = apply_incremental_state(
            items,
            only_new=only_new,
            mark_seen=mark_seen,
            state_path=state_path,
        )
    errors = [error for result in results for error in result.errors]
    return {
        "ok": all(result.ok for result in results),
        "items": [item.to_dict() for item in items],
        "errors": [error.to_dict() for error in errors],
        "meta": {
            "source_results": {result.source_type: {"ok": result.ok, "items": len(result.items), "errors": len(result.errors)} for result in results},
            "start_date": start_date,
            "end_date": end_date,
            **incremental_meta,
        },
    }
