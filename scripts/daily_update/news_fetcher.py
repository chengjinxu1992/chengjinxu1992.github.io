"""Fetch latest news about Chengjin Xu (徐铖晋) and DataArc Technology (数创弧光)."""

from __future__ import annotations

import logging
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Set

import requests

from .config import Config
from .llm_client import LLMClient

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}


def _parse_rss_date(raw_date: str) -> str:
    """Convert an RFC 2822 or ISO date string into YYYY.MM."""
    if not raw_date:
        return datetime.now().strftime("%Y.%m")
    try:
        dt = parsedate_to_datetime(raw_date)
        return dt.strftime("%Y.%m")
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
        return dt.strftime("%Y.%m")
    except Exception:
        return datetime.now().strftime("%Y.%m")


def fetch_google_news_rss(query: str, lang: str = "zh-CN", gl: str = "CN") -> List[Dict[str, Any]]:
    """Fetch news candidates from Google News RSS (no API key required)."""
    encoded = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl={lang}&gl={gl}&ceid={gl}:{lang}"
    items: List[Dict[str, Any]] = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        for item in root.findall("./channel/item")[:10]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            source = (item.findtext("source") or "").strip()
            if title and link:
                items.append(
                    {
                        "title": title,
                        "url": link,
                        "date": _parse_rss_date(pub_date),
                        "published_raw": pub_date,
                        "source": source or "Google News",
                        "query": query,
                    }
                )
    except Exception as exc:
        logger.warning("Google News RSS failed for query %s: %s", query, exc)
    return items


def fetch_bing_news_rss(query: str) -> List[Dict[str, Any]]:
    """Fetch news candidates from Bing News RSS."""
    encoded = urllib.parse.quote(query)
    url = f"https://www.bing.com/news/search?q={encoded}&format=rss"
    items: List[Dict[str, Any]] = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        for item in root.findall("./channel/item")[:10]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            desc = (item.findtext("description") or "").strip()
            if title and link:
                items.append(
                    {
                        "title": title,
                        "snippet": desc[:300],
                        "url": link,
                        "date": _parse_rss_date(pub_date),
                        "published_raw": pub_date,
                        "source": "Bing News",
                        "query": query,
                    }
                )
    except Exception as exc:
        logger.warning("Bing News RSS failed for query %s: %s", query, exc)
    return items


def fetch_tavily_news(query: str, api_key: str) -> List[Dict[str, Any]]:
    """Optional high-quality web/news search via Tavily API."""
    if not api_key:
        return []
    items: List[Dict[str, Any]] = []
    try:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": query,
                "topic": "news",
                "days": 14,
                "max_results": 5,
            },
            timeout=25,
        )
        resp.raise_for_status()
        for res in resp.json().get("results", []):
            items.append(
                {
                    "title": res.get("title", ""),
                    "snippet": (res.get("content") or "")[:400],
                    "url": res.get("url", ""),
                    "date": _parse_rss_date(res.get("published_date", "")),
                    "source": "Tavily",
                    "query": query,
                }
            )
    except Exception as exc:
        logger.warning("Tavily news search failed for %s: %s", query, exc)
    return items


def fetch_github_org_updates(config: Config) -> List[Dict[str, Any]]:
    """Check DataArcTech GitHub org for newly published notable open-source repos."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "chengjin-xu-homepage-updater/1.0",
    }
    if config.github_token:
        headers["Authorization"] = f"Bearer {config.github_token}"

    items: List[Dict[str, Any]] = []
    try:
        resp = requests.get(
            f"https://api.github.com/orgs/{config.github_org}/repos",
            params={"sort": "created", "direction": "desc", "per_page": 10},
            headers=headers,
            timeout=15,
        )
        resp.raise_for_status()
        for repo in resp.json():
            stars = int(repo.get("stargazers_count", 0))
            if stars >= 100:
                created = (repo.get("created_at") or "")[:7].replace("-", ".")
                items.append(
                    {
                        "title": f"DataArcTech open-source repo {repo['name']} ({stars} stars)",
                        "snippet": repo.get("description") or "",
                        "url": repo.get("html_url", ""),
                        "date": created or datetime.now().strftime("%Y.%m"),
                        "source": "GitHub DataArcTech",
                        "stars": stars,
                    }
                )
    except Exception as exc:
        logger.warning("GitHub org lookup failed for %s: %s", config.github_org, exc)
    return items


def fetch_curated_news(
    config: Config,
    llm: LLMClient,
    existing_news_texts: List[str],
    seen_urls: Set[str],
) -> tuple[List[Dict[str, Any]], List[str], str]:
    """Gather personal & DataArc company news and curate via LLM.

    Returns (curated_news_items, newly_seen_urls, status_note).
    """
    raw_candidates: List[Dict[str, Any]] = []
    dedup_urls: Set[str] = set(seen_urls)
    new_urls: List[str] = []

    for q in config.news_queries:
        lang, gl = ("zh-CN", "CN") if any("\u4e00" <= ch <= "\u9fff" for ch in q) else ("en-US", "US")
        batch = fetch_google_news_rss(q, lang=lang, gl=gl)
        batch.extend(fetch_bing_news_rss(q))
        if config.tavily_api_key:
            batch.extend(fetch_tavily_news(q, config.tavily_api_key))

        for item in batch:
            u = item.get("url", "").strip()
            if u and u not in dedup_urls:
                dedup_urls.add(u)
                new_urls.append(u)
                raw_candidates.append(item)

    for gh_item in fetch_github_org_updates(config):
        u = gh_item.get("url", "").strip()
        if u and u not in dedup_urls:
            dedup_urls.add(u)
            new_urls.append(u)
            raw_candidates.append(gh_item)

    if not raw_candidates:
        return [], [], "No new personal/DataArc news candidates found."

    if not llm.enabled:
        return (
            [],
            new_urls,
            f"Found {len(raw_candidates)} news candidates, but skipped auto-insertion because no LLM API key is set (to avoid noisy news).",
        )

    curated = llm.filter_and_format_news(raw_candidates, existing_news_texts)
    return (
        curated,
        new_urls,
        f"Evaluated {len(raw_candidates)} news candidates; curated {len(curated)} high-signal item(s).",
    )
