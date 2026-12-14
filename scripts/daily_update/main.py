"""Main entry point for the daily homepage update pipeline."""

from __future__ import annotations

import argparse
import html as html_lib
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set

from .config import Config
from .feishu_mail import AcceptedPaperNotice, fetch_acceptance_notices
from .html_updater import (
    NewsEntry,
    PublicationEntry,
    extract_existing_news,
    extract_existing_publications,
    insert_news_items,
    insert_publications,
    strip_findings_label,
    update_github_star_badges,
    update_paper_citation_badges,
    update_scholar_metrics,
)
from .llm_client import LLMClient
from .news_fetcher import fetch_curated_news
from .paper_enricher import enrich_paper, fetch_github_repo_stats, titles_match
from .scholar import ScholarProfile, fetch_scholar_profile

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("daily_update")


def load_state(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Failed to parse state file %s: %s", path, exc)
    return {
        "last_run_utc": None,
        "processed_feishu_message_ids": [],
        "seen_news_urls": [],
        "last_scholar_stats": {},
    }


def save_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Cap lists so state.json stays compact over years of daily runs
    state["processed_feishu_message_ids"] = state.get(
        "processed_feishu_message_ids", []
    )[-500:]
    state["seen_news_urls"] = state.get("seen_news_urls", [])[-500:]
    path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _notice_to_pub_and_news(
    notice: AcceptedPaperNotice, config: Config
) -> tuple[PublicationEntry, NewsEntry]:
    """Enrich an accepted paper notice with arXiv/Semantic Scholar metadata."""
    enriched = enrich_paper(notice.title, config)
    authors = notice.authors or enriched.authors or config.author_name_en
    pdf_url = notice.paper_url or enriched.pdf_url
    venue_full = notice.venue_full or notice.venue_short or enriched.venue or "Accepted Paper"
    extra_badge = ""
    if notice.presentation_type and notice.presentation_type.lower() in ("oral", "spotlight"):
        extra_badge = f"({notice.presentation_type} Paper)"

    pub = PublicationEntry(
        title=notice.title,
        authors=authors,
        venue_full=venue_full,
        year=notice.year or enriched.year or datetime.now().year,
        pdf_url=pdf_url,
        extra_badge=extra_badge,
    )

    short_safe = html_lib.escape(notice.short_title or notice.title)
    venue_short_safe = html_lib.escape(notice.venue_short or venue_full)
    title_link = (
        f'<a href="{html_lib.escape(pdf_url)}">{short_safe}</a>'
        if pdf_url
        else f'<a href="#">{short_safe}</a>'
    )
    venue_link = (
        f'<a href="{html_lib.escape(notice.venue_url)}">{venue_short_safe}</a>'
        if notice.venue_url
        else venue_short_safe
    )
    suffix = ""
    if notice.presentation_type and notice.presentation_type.lower() == "oral":
        suffix = " as an oral paper"
    news_html = f"{title_link} was accepted to {venue_link}{suffix}."
    news = NewsEntry(
        date=notice.news_month or datetime.now().strftime("%Y.%m"),
        html_text=news_html,
        source=f"Feishu Mail ({notice.message_id})",
    )
    return pub, news


def _clean_scholar_venue(venue: str) -> str:
    """Strip truncated page numbers/ellipses and 'Findings' from Google Scholar venues."""
    import re
    cleaned = venue.replace("\u00a0", " ").strip()
    cleaned = re.sub(r",?\s*\d+\s*[–-]\s*\d+\s*(,\s*20\d{2})?$", r"\1", cleaned)
    cleaned = re.sub(r",?\s*\d+\s*…\s*(,\s*20\d{2})?$", r"\1", cleaned)
    return strip_findings_label(cleaned).strip(" ,")


def _venue_group_key(venue: str, year: int) -> str:
    """Group key for merging multiple papers accepted to the SAME conference & year."""
    low = (venue or "").lower()
    for name in ("iclr", "neurips", "icml", "acl", "emnlp", "naacl", "eacl", "www", "aaai", "kdd", "sigir", "tkde", "log"):
        if name in low:
            return f"{name}-{year}"
    return f"{low.strip()}-{year}"


def _discover_new_scholar_papers(
    profile: ScholarProfile,
    existing_pub_texts: List[str],
    config: Config,
) -> List[PublicationEntry]:
    """Find recently published top-venue papers on Google Scholar not yet in index.html."""
    top_venue_tokens = (
        "iclr",
        "neurips",
        "icml",
        "acl",
        "emnlp",
        "naacl",
        "eacl",
        "www",
        "web conference",
        "aaai",
        "kdd",
        "sigir",
        "tkde",
        "log",
        "the innovation",
    )
    current_year = datetime.now().year
    additions: List[PublicationEntry] = []

    for sp in profile.papers:
        if not sp.title or not sp.year or sp.year < current_year - 1:
            continue
        if any(titles_match(sp.title, ex) for ex in existing_pub_texts):
            continue
        venue_low = (sp.venue or "").lower()
        # Only auto-add papers with a recognized peer-reviewed venue (skip bare arXiv preprints)
        if not any(tok in venue_low for tok in top_venue_tokens):
            continue

        enriched = enrich_paper(sp.title, config)
        additions.append(
            PublicationEntry(
                title=sp.title,
                authors=enriched.authors or sp.authors or config.author_name_en,
                venue_full=_clean_scholar_venue(sp.venue),
                year=sp.year,
                pdf_url=enriched.pdf_url or sp.url,
            )
        )
    return additions


def build_markdown_report(
    changes: List[str],
    status_notes: List[str],
    skipped: List[str],
    dry_run: bool,
) -> str:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"## Daily Homepage Auto-Update Report ({now_str})",
        "",
        f"Mode: `{'DRY RUN' if dry_run else 'APPLY'}`",
        "",
        "### Summary of Changes",
    ]
    if changes:
        for ch in changes:
            lines.append(f"- {ch}")
    else:
        lines.append("- No homepage content changes detected today.")

    lines.extend(["", "### Data Source Status"])
    for note in status_notes:
        lines.append(f"- {note}")

    if skipped:
        lines.extend(["", "### Deduplicated / Skipped Items"])
        for sk in skipped[:20]:
            lines.append(f"- {sk}")

    lines.append("")
    return "\n".join(lines)


def run_pipeline(args: argparse.Namespace) -> int:
    config = Config.from_env()
    llm = LLMClient(config)
    state = load_state(config.state_file_path)

    html_text = config.index_html_path.read_text(encoding="utf-8")
    existing_pubs = extract_existing_publications(html_text)
    existing_news = extract_existing_news(html_text)

    all_changes: List[str] = []
    all_skipped: List[str] = []
    status_notes: List[str] = []

    new_pubs: List[PublicationEntry] = []
    new_news: List[NewsEntry] = []

    # 1. Google Scholar (metrics + citation badges + newly published peer-reviewed papers)
    if not args.skip_scholar:
        profile = fetch_scholar_profile(config)
        if profile.error:
            status_notes.append(f"Scholar: {profile.error}")
        else:
            status_notes.append(
                f"Scholar ({profile.source}): citations={profile.citations}, "
                f"h-index={profile.h_index}, i10-index={profile.i10_index}, "
                f"papers={profile.total_papers}"
            )
            html_text, m_changes = update_scholar_metrics(
                html_text,
                citations=profile.citations,
                h_index=profile.h_index,
                i10_index=profile.i10_index,
                total_papers=profile.total_papers,
            )
            all_changes.extend(m_changes)

            cite_map = {
                p.title: p.citations for p in profile.papers if p.title and p.citations
            }
            html_text, c_changes = update_paper_citation_badges(html_text, cite_map)
            all_changes.extend(c_changes)

            scholar_new = _discover_new_scholar_papers(profile, existing_pubs, config)
            new_pubs.extend(scholar_new)
            # Group newly discovered papers by (conference, year): merge same-conference papers,
            # keep different conferences as separate News items, and never mention 'Findings'.
            grouped: Dict[str, List[PublicationEntry]] = {}
            for pub in scholar_new:
                key = _venue_group_key(pub.venue_full, pub.year)
                grouped.setdefault(key, []).append(pub)
            today_ym = datetime.now().strftime("%Y.%m")
            for group_pubs in grouped.values():
                venue_safe = html_lib.escape(strip_findings_label(group_pubs[0].venue_full))
                links = []
                for p in group_pubs:
                    short_safe = html_lib.escape(p.title.split(":")[0].strip() or p.title)
                    links.append(
                        f'<a href="{html_lib.escape(p.pdf_url)}">{short_safe}</a>'
                        if p.pdf_url
                        else f'<a href="#">{short_safe}</a>'
                    )
                if len(links) == 1:
                    news_html = f"{links[0]} was accepted to {venue_safe}."
                elif len(links) == 2:
                    news_html = f"Two papers, {links[0]} and {links[1]}, were accepted to {venue_safe}."
                else:
                    joined = ", ".join(links[:-1]) + f", and {links[-1]}"
                    news_html = f"{len(links)} papers were accepted to {venue_safe}: {joined}."
                new_news.append(
                    NewsEntry(date=today_ym, html_text=news_html, source="Google Scholar")
                )

            state["last_scholar_stats"] = {
                "source": profile.source,
                "citations": profile.citations,
                "h_index": profile.h_index,
                "i10_index": profile.i10_index,
                "total_papers": profile.total_papers,
            }

    # 2. Feishu Mail (paper acceptance notifications)
    if not args.skip_feishu:
        processed_ids: Set[str] = set(state.get("processed_feishu_message_ids", []))
        notices, scanned_ids, feishu_note = fetch_acceptance_notices(
            config, llm, processed_ids
        )
        status_notes.append(f"Feishu Mail: {feishu_note}")
        if scanned_ids:
            state.setdefault("processed_feishu_message_ids", []).extend(scanned_ids)

        for notice in notices:
            pub, news_item = _notice_to_pub_and_news(notice, config)
            new_pubs.append(pub)
            new_news.append(news_item)

    # 3. GitHub repo stats (e.g. DataArc-SynData-Toolkit star count)
    if not args.skip_github:
        repo_stats = fetch_github_repo_stats(config)
        if repo_stats:
            summary_parts = [
                f"{repo}: {info['stars']} stars" for repo, info in repo_stats.items()
            ]
            status_notes.append("GitHub Repos: " + ", ".join(summary_parts))
            html_text, gh_changes = update_github_star_badges(html_text, repo_stats)
            all_changes.extend(gh_changes)
        else:
            status_notes.append("GitHub Repos: No repo stats retrieved.")

    # 4. Personal & DataArc (数创弧光) News
    if not args.skip_news:
        seen_urls: Set[str] = set(state.get("seen_news_urls", []))
        curated_news, new_urls, news_note = fetch_curated_news(
            config, llm, existing_news, seen_urls
        )
        status_notes.append(f"News Search: {news_note}")
        if new_urls:
            state.setdefault("seen_news_urls", []).extend(new_urls)
        for item in curated_news:
            if item.get("date") and item.get("html_text"):
                new_news.append(
                    NewsEntry(
                        date=str(item["date"]),
                        html_text=str(item["html_text"]),
                        source=str(item.get("source_url", "")),
                    )
                )

    # 5. Apply publications & news insertions cleanly
    if new_pubs:
        html_text, p_changes, p_skipped = insert_publications(html_text, new_pubs)
        all_changes.extend(p_changes)
        all_skipped.extend(p_skipped)

    if new_news:
        html_text, n_changes, n_skipped = insert_news_items(html_text, new_news)
        all_changes.extend(n_changes)
        all_skipped.extend(n_skipped)

    # 6. Write outputs
    report = build_markdown_report(
        all_changes, status_notes, all_skipped, dry_run=args.dry_run
    )
    print(report)

    if args.report_path:
        Path(args.report_path).write_text(report, encoding="utf-8")

    if not args.dry_run:
        if all_changes:
            config.index_html_path.write_text(html_text, encoding="utf-8")
            logger.info("Updated %s with %d change(s).", config.index_html_path, len(all_changes))
        # Only update state.json if homepage changed or new emails/news were scanned
        state["last_run_utc"] = datetime.now(timezone.utc).isoformat()
        if all_changes:
            save_state(config.state_file_path, state)
    else:
        logger.info("Dry-run complete; no files were modified.")

    return 0


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Daily automated updater for Chengjin Xu's personal homepage."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview all detected updates without modifying index.html or state.json.",
    )
    parser.add_argument("--skip-scholar", action="store_true", help="Skip Google Scholar check.")
    parser.add_argument("--skip-feishu", action="store_true", help="Skip Feishu Mail check.")
    parser.add_argument("--skip-news", action="store_true", help="Skip personal/company news check.")
    parser.add_argument("--skip-github", action="store_true", help="Skip GitHub repo stats check.")
    parser.add_argument(
        "--report-path",
        type=str,
        default="",
        help="Optional path to write the Markdown update report (used as GitHub PR body).",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run_pipeline(parse_args()))
