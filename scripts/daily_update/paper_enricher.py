"""Enrich paper metadata (arXiv / Semantic Scholar) and GitHub repo stats."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Dict, Optional

import requests

from .config import Config

logger = logging.getLogger(__name__)


@dataclass
class EnrichedPaperMeta:
    title: str
    authors: str = ""
    abstract: str = ""
    pdf_url: str = ""
    venue: str = ""
    year: Optional[int] = None
    citations: int = 0


def normalize_title(title: str) -> str:
    """Normalize a paper title for fuzzy deduplication."""
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def titles_match(t1: str, t2: str) -> bool:
    n1, n2 = normalize_title(t1), normalize_title(t2)
    if not n1 or not n2:
        return False
    if n1 == n2:
        return True
    # Substring match for shortened titles (e.g. "Think-on-Graph 2.0")
    shorter, longer = (n1, n2) if len(n1) <= len(n2) else (n2, n1)
    return len(shorter) >= 14 and shorter in longer


def lookup_arxiv(title: str) -> Optional[EnrichedPaperMeta]:
    """Query arXiv Atom API by exact/fuzzy paper title."""
    clean_q = re.sub(r"[^\w\s-]", " ", title).strip()
    if not clean_q:
        return None
    try:
        resp = requests.get(
            "https://export.arxiv.org/api/query",
            params={"search_query": f'ti:"{clean_q}"', "max_results": 3},
            timeout=20,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns):
            entry_title = " ".join(
                (entry.findtext("atom:title", default="", namespaces=ns)).split()
            )
            if not titles_match(title, entry_title):
                continue
            authors = ", ".join(
                a.findtext("atom:name", default="", namespaces=ns).strip()
                for a in entry.findall("atom:author", ns)
            )
            abstract = " ".join(
                (entry.findtext("atom:summary", default="", namespaces=ns)).split()
            )
            arxiv_id_url = entry.findtext("atom:id", default="", namespaces=ns).strip()
            # Convert http://arxiv.org/abs/... to https://arxiv.org/abs/...
            pdf_url = arxiv_id_url.replace("http://", "https://")
            published = entry.findtext("atom:published", default="", namespaces=ns)
            year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
            return EnrichedPaperMeta(
                title=entry_title,
                authors=authors,
                abstract=abstract,
                pdf_url=pdf_url,
                year=year,
            )
    except Exception as exc:
        logger.warning("arXiv lookup failed for '%s': %s", title, exc)
    return None


def lookup_semantic_scholar_paper(
    title: str, config: Config
) -> Optional[EnrichedPaperMeta]:
    """Query Semantic Scholar Graph API for paper authors, PDF, venue, and citations."""
    headers = {"User-Agent": "chengjin-xu-homepage-updater/1.0"}
    if config.semantic_scholar_api_key:
        headers["x-api-key"] = config.semantic_scholar_api_key

    try:
        resp = requests.get(
            "https://api.semanticscholar.org/graph/v1/paper/search",
            params={
                "query": title,
                "limit": 3,
                "fields": "title,authors,year,venue,citationCount,openAccessPdf,url,abstract",
            },
            headers=headers,
            timeout=20,
        )
        resp.raise_for_status()
        for item in resp.json().get("data", []):
            cand_title = item.get("title", "")
            if not titles_match(title, cand_title):
                continue
            authors = ", ".join(
                a.get("name", "") for a in item.get("authors", []) if a.get("name")
            )
            oa_pdf = (item.get("openAccessPdf") or {}).get("url") or ""
            return EnrichedPaperMeta(
                title=cand_title,
                authors=authors,
                abstract=item.get("abstract") or "",
                pdf_url=oa_pdf or item.get("url") or "",
                venue=item.get("venue") or "",
                year=item.get("year"),
                citations=item.get("citationCount") or 0,
            )
    except Exception as exc:
        logger.warning("Semantic Scholar lookup failed for '%s': %s", title, exc)
    return None


def enrich_paper(title: str, config: Config) -> EnrichedPaperMeta:
    """Combine arXiv and Semantic Scholar metadata for a paper."""
    merged = EnrichedPaperMeta(title=title)
    arxiv = lookup_arxiv(title)
    if arxiv:
        merged.authors = arxiv.authors or merged.authors
        merged.abstract = arxiv.abstract or merged.abstract
        merged.pdf_url = arxiv.pdf_url or merged.pdf_url
        merged.year = arxiv.year or merged.year

    # Only hit Semantic Scholar if arXiv didn't already give us authors + PDF
    if not (merged.authors and merged.pdf_url):
        s2 = lookup_semantic_scholar_paper(title, config)
        if s2:
            merged.authors = merged.authors or s2.authors
            merged.abstract = merged.abstract or s2.abstract
            merged.pdf_url = merged.pdf_url or s2.pdf_url
            merged.venue = s2.venue or merged.venue
            merged.year = merged.year or s2.year
            merged.citations = max(merged.citations, s2.citations)

    return merged


def fetch_github_repo_stats(config: Config) -> Dict[str, Dict[str, object]]:
    """Fetch live star counts and latest releases for tracked GitHub repositories."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "chengjin-xu-homepage-updater/1.0",
    }
    if config.github_token:
        headers["Authorization"] = f"Bearer {config.github_token}"

    results: Dict[str, Dict[str, object]] = {}
    for repo in config.tracked_repos:
        try:
            resp = requests.get(
                f"https://api.github.com/repos/{repo}", headers=headers, timeout=15
            )
            resp.raise_for_status()
            data = resp.json()
            results[repo] = {
                "stars": int(data.get("stargazers_count", 0)),
                "html_url": data.get("html_url", f"https://github.com/{repo}"),
                "description": data.get("description") or "",
                "pushed_at": data.get("pushed_at") or "",
            }
        except Exception as exc:
            logger.warning("GitHub API lookup failed for %s: %s", repo, exc)
    return results
