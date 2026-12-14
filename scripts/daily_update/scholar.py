"""Fetch author metrics and publications from Google Scholar (with API fallbacks)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from .config import Config

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


@dataclass
class ScholarPaper:
    title: str
    authors: str = ""
    venue: str = ""
    year: Optional[int] = None
    citations: int = 0
    url: str = ""
    source: str = "google_scholar"


@dataclass
class ScholarProfile:
    citations: Optional[int] = None
    h_index: Optional[int] = None
    i10_index: Optional[int] = None
    total_papers: Optional[int] = None
    papers: List[ScholarPaper] = field(default_factory=list)
    source: str = ""
    error: str = ""


def _parse_int(text: str) -> Optional[int]:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def fetch_via_serpapi(config: Config) -> Optional[ScholarProfile]:
    """Use SerpApi Google Scholar Author API when SERPAPI_KEY is configured."""
    if not config.serpapi_key:
        return None
    try:
        resp = requests.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "google_scholar_author",
                "author_id": config.google_scholar_id,
                "hl": "en",
                "sort": "pubdate",
                "num": 100,
                "api_key": config.serpapi_key,
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()

        profile = ScholarProfile(source="serpapi_google_scholar")
        table = data.get("cited_by", {}).get("table", [])
        for row in table:
            if "citations" in row:
                profile.citations = _parse_int(str(row["citations"].get("all", "")))
            elif "h_index" in row:
                profile.h_index = _parse_int(str(row["h_index"].get("all", "")))
            elif "i10_index" in row:
                profile.i10_index = _parse_int(str(row["i10_index"].get("all", "")))

        articles = data.get("articles", [])
        profile.total_papers = len(articles)
        for art in articles:
            profile.papers.append(
                ScholarPaper(
                    title=art.get("title", "").strip(),
                    authors=art.get("authors", "").strip(),
                    venue=art.get("publication", "").strip(),
                    year=_parse_int(str(art.get("year", ""))),
                    citations=_parse_int(
                        str(art.get("cited_by", {}).get("value", "0"))
                    )
                    or 0,
                    url=art.get("link", ""),
                    source="serpapi_google_scholar",
                )
            )
        return profile
    except Exception as exc:
        logger.warning("SerpApi Google Scholar fetch failed: %s", exc)
        return None


def fetch_google_scholar_direct(config: Config) -> Optional[ScholarProfile]:
    """Fetch Google Scholar profile HTML directly (gracefully aborts on CAPTCHA/block)."""
    url = (
        f"https://scholar.google.com/citations"
        f"?user={config.google_scholar_id}&hl=en&cstart=0&pagesize=100&sortby=pubdate"
    )
    try:
        resp = requests.get(url, headers=DEFAULT_HEADERS, timeout=25)
        if resp.status_code != 200:
            logger.warning("Google Scholar returned HTTP %s", resp.status_code)
            return None

        html = resp.text
        lowered = html.lower()
        if (
            "gs_captcha" in lowered
            or "recaptcha" in lowered
            or "unusual traffic" in lowered
            or "gsc_rsb_std" not in html
        ):
            logger.warning(
                "Google Scholar blocked or challenged the request; falling back to open APIs."
            )
            return None

        soup = BeautifulSoup(html, "html.parser")
        profile = ScholarProfile(source="google_scholar_direct")

        # Metrics table: [Citations_all, Citations_recent, h_all, h_recent, i10_all, i10_recent]
        stat_cells = soup.select("#gsc_rsb_st td.gsc_rsb_std")
        if len(stat_cells) >= 5:
            profile.citations = _parse_int(stat_cells[0].get_text(strip=True))
            profile.h_index = _parse_int(stat_cells[2].get_text(strip=True))
            profile.i10_index = _parse_int(stat_cells[4].get_text(strip=True))

        rows = soup.select("tr.gsc_a_tr")
        for row in rows:
            title_el = row.select_one("a.gsc_a_at")
            if not title_el:
                continue
            title = title_el.get_text(strip=True)
            href = title_el.get("href", "")
            paper_url = (
                f"https://scholar.google.com{href}" if href.startswith("/") else href
            )
            grays = row.select("div.gs_gray")
            authors = grays[0].get_text(strip=True) if len(grays) > 0 else ""
            venue = grays[1].get_text(strip=True) if len(grays) > 1 else ""
            cite_el = row.select_one("a.gsc_a_ac")
            year_el = row.select_one("span.gsc_a_h")
            profile.papers.append(
                ScholarPaper(
                    title=title,
                    authors=authors,
                    venue=venue,
                    year=_parse_int(year_el.get_text(strip=True) if year_el else ""),
                    citations=_parse_int(
                        cite_el.get_text(strip=True) if cite_el else ""
                    )
                    or 0,
                    url=paper_url,
                    source="google_scholar_direct",
                )
            )

        profile.total_papers = len(profile.papers)
        return profile
    except Exception as exc:
        logger.warning("Direct Google Scholar fetch failed: %s", exc)
        return None


def fetch_semantic_scholar_fallback(config: Config) -> Optional[ScholarProfile]:
    """Fallback to Semantic Scholar Author Search API if Google Scholar is unavailable."""
    headers: Dict[str, str] = {"User-Agent": DEFAULT_HEADERS["User-Agent"]}
    if config.semantic_scholar_api_key:
        headers["x-api-key"] = config.semantic_scholar_api_key

    try:
        search_resp = requests.get(
            "https://api.semanticscholar.org/graph/v1/author/search",
            params={
                "query": config.author_name_en,
                "fields": "name,paperCount,citationCount,hIndex,papers.title,papers.year,papers.venue,papers.citationCount,papers.url,papers.authors",
                "limit": 5,
            },
            headers=headers,
            timeout=25,
        )
        search_resp.raise_for_status()
        candidates = search_resp.json().get("data", [])
        if not candidates:
            return None

        # Pick the candidate whose publications match known Chengjin Xu landmarks
        best: Optional[Dict[str, Any]] = None
        for cand in candidates:
            titles = " ".join(
                (p.get("title") or "").lower() for p in cand.get("papers", [])
            )
            if any(
                kw in titles
                for kw in ("think-on-graph", "llm-as-a-judge", "synthesize-on-graph")
            ):
                best = cand
                break
        if best is None:
            best = max(candidates, key=lambda c: c.get("citationCount", 0))

        profile = ScholarProfile(
            citations=best.get("citationCount"),
            h_index=best.get("hIndex"),
            i10_index=None,  # Semantic Scholar does not report i10-index
            total_papers=best.get("paperCount"),
            source="semantic_scholar_fallback",
        )
        for p in best.get("papers", []):
            authors_str = ", ".join(
                a.get("name", "") for a in p.get("authors", []) if a.get("name")
            )
            profile.papers.append(
                ScholarPaper(
                    title=(p.get("title") or "").strip(),
                    authors=authors_str,
                    venue=(p.get("venue") or "").strip(),
                    year=p.get("year"),
                    citations=p.get("citationCount") or 0,
                    url=p.get("url") or "",
                    source="semantic_scholar_fallback",
                )
            )
        return profile
    except Exception as exc:
        logger.warning("Semantic Scholar fallback failed: %s", exc)
        return None


def fetch_scholar_profile(config: Config) -> ScholarProfile:
    """Fetch scholar profile using SerpApi -> Direct Google Scholar -> Semantic Scholar."""
    for fetcher in (
        fetch_via_serpapi,
        fetch_google_scholar_direct,
        fetch_semantic_scholar_fallback,
    ):
        result = fetcher(config)
        if result is not None and (result.citations or result.papers):
            logger.info(
                "Fetched scholar profile via %s: citations=%s, h=%s, i10=%s, papers=%d",
                result.source,
                result.citations,
                result.h_index,
                result.i10_index,
                len(result.papers),
            )
            return result

    return ScholarProfile(error="All scholar data sources failed or were blocked.")
