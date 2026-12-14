"""Surgical HTML parser and updater for Chengjin Xu's index.html homepage.

Uses BeautifulSoup for reading existing items, and targeted string/regex updates
for modifying index.html so Pull Request diffs stay minimal and readable.
"""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from bs4 import BeautifulSoup

from .paper_enricher import normalize_title, titles_match


@dataclass
class PublicationEntry:
    title: str
    authors: str
    venue_full: str
    year: int
    pdf_url: str = ""
    extra_badge: str = ""  # e.g. "(Oral Paper)" or "(1200 citations)"
    code_url: str = ""


@dataclass
class NewsEntry:
    date: str  # e.g. "2026.05"
    html_text: str  # inner HTML after <span class="news-date">[YYYY.MM]</span>
    source: str = ""


@dataclass
class UpdateResult:
    html: str
    changes: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.changes)


def format_floor_plus(value: int, step: int) -> str:
    """Format e.g. 4230 with step 100 -> '4200+', or 58 with step 10 -> '50+'."""
    floored = (value // step) * step
    return f"{floored}+"


def format_stars_compact(stars: int) -> str:
    """Format GitHub stars like '1k+', '1.2k+', '2k+'."""
    if stars >= 1000:
        tenths = stars // 100
        if tenths % 10 == 0:
            return f"{tenths // 10}k+"
        return f"{tenths / 10:.1f}k+"
    return f"{stars}"


def strip_findings_label(text: str) -> str:
    """Remove 'Findings' wording from venue/news text per homepage style preference."""
    cleaned = re.sub(
        r"Findings of the Association for Computational Linguistics:\s*",
        "",
        text or "",
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s*\(\s*Findings\s*\)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bFindings\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.)])", r"\1", cleaned)
    return cleaned.strip(" ,")


def bold_author_name(authors: str, target: str = "Chengjin Xu") -> str:
    """Wrap Chengjin Xu (or variants like Cheng-Jin Xu / C Xu) in <b>...</b>."""
    if not authors:
        return f"<b>{target}</b>"
    if "<b>" in authors and "Xu</b>" in authors:
        return authors
    for variant in (target, "Cheng-Jin Xu", "C Xu", "C. Xu"):
        if re.search(rf"\b{re.escape(variant)}\b", authors):
            return re.sub(
                rf"\b{re.escape(variant)}\b", f"<b>{variant}</b>", authors, count=1
            )
    return authors


def extract_existing_publications(html_text: str) -> List[str]:
    """Return text of all existing publication items in index.html."""
    soup = BeautifulSoup(html_text, "html.parser")
    pub_anchor = soup.find("a", attrs={"name": "publication"})
    if not pub_anchor:
        return []
    container = pub_anchor.find_next_sibling("div", class_="container")
    if not container:
        return []
    return [
        " ".join(li.get_text(" ", strip=True).split())
        for li in container.select(".publication-item li")
    ]


def extract_existing_news(html_text: str) -> List[str]:
    """Return text of all existing news items in index.html."""
    soup = BeautifulSoup(html_text, "html.parser")
    return [
        " ".join(item.get_text(" ", strip=True).split())
        for item in soup.select(".news-container .news-item")
    ]


def update_scholar_metrics(
    html_text: str,
    citations: Optional[int],
    h_index: Optional[int],
    i10_index: Optional[int],
    total_papers: Optional[int],
) -> Tuple[str, List[str]]:
    """Update hero stat cards and intro paragraph when metrics increase."""
    changes: List[str] = []
    updated = html_text

    def _replace_stat(label: str, new_val: str, min_check: bool = True) -> None:
        nonlocal updated
        pattern = re.compile(
            rf'(<span class="stat-number">)([^<]+)(</span>\s*<span class="stat-label">{re.escape(label)}</span>)'
        )
        m = pattern.search(updated)
        if not m:
            return
        old_val = m.group(2).strip()
        if old_val == new_val:
            return
        if min_check:
            old_num = int(re.sub(r"[^\d]", "", old_val) or "0")
            new_num = int(re.sub(r"[^\d]", "", new_val) or "0")
            if new_num <= old_num:
                return
        updated = pattern.sub(rf"\g<1>{new_val}\g<3>", updated, count=1)
        changes.append(f"Updated hero stat `{label}`: `{old_val}` → `{new_val}`")

    if total_papers and total_papers >= 50:
        papers_label = format_floor_plus(total_papers, 10)
        _replace_stat("Papers", papers_label)
        papers_num = (total_papers // 10) * 10
        intro_papers_pat = re.compile(r"(published over <strong>)(\d+)( papers</strong>)")
        m_ip = intro_papers_pat.search(updated)
        if m_ip and papers_num > int(m_ip.group(2)):
            updated = intro_papers_pat.sub(
                rf"\g<1>{papers_num}\g<3>", updated, count=1
            )
            changes.append(
                f"Updated intro paper count: `{m_ip.group(2)}` → `{papers_num}`"
            )

    if citations and citations >= 4000:
        # Step by 100 for hero card (e.g. 4100+, 4200+, 5000+)
        cites_card = format_floor_plus(citations, 100)
        _replace_stat("Citations", cites_card)

        # Update intro paragraph citations & indices if present
        cites_comma = f"{(citations // 100) * 100:,}"
        intro_cite_pat = re.compile(
            r"(with more than <strong>)([\d,]+)( citations</strong>)"
        )
        m_ic = intro_cite_pat.search(updated)
        if m_ic:
            old_c = int(m_ic.group(2).replace(",", ""))
            new_c = (citations // 100) * 100
            if new_c > old_c:
                updated = intro_cite_pat.sub(
                    rf"\g<1>{cites_comma}\g<3>", updated, count=1
                )
                changes.append(
                    f"Updated intro citation count: `{m_ic.group(2)}` → `{cites_comma}`"
                )

    if h_index and h_index > 0:
        _replace_stat("h-index", str(h_index))
        intro_h = re.compile(r"(Google Scholar, h-index:\s*)(\d+)")
        m_h = intro_h.search(updated)
        if m_h and h_index > int(m_h.group(2)):
            updated = intro_h.sub(rf"\g<1>{h_index}", updated, count=1)
            changes.append(
                f"Updated intro h-index: `{m_h.group(2)}` → `{h_index}`"
            )

    if i10_index and i10_index > 0:
        _replace_stat("i10-index", str(i10_index))
        intro_i10 = re.compile(r"(i10-index:\s*)(\d+)")
        m_i10 = intro_i10.search(updated)
        if m_i10 and i10_index > int(m_i10.group(2)):
            updated = intro_i10.sub(rf"\g<1>{i10_index}", updated, count=1)
            changes.append(
                f"Updated intro i10-index: `{m_i10.group(2)}` → `{i10_index}`"
            )

    return updated, changes


def update_paper_citation_badges(
    html_text: str, paper_citations: Dict[str, int]
) -> Tuple[str, List[str]]:
    """Update inline '(N citations)' badges for existing papers when citations grow."""
    changes: List[str] = []
    updated = html_text

    # Find publication items that already display a (NNNN citations) badge
    item_pat = re.compile(
        r'(<div class="publication-item">[\s\S]*?<b>\()(\d+)(\s+citations\)</b>[\s\S]*?</div>)'
    )
    for m in list(item_pat.finditer(html_text)):
        block = m.group(0)
        old_cites = int(m.group(2))
        block_norm = normalize_title(BeautifulSoup(block, "html.parser").get_text(" "))
        for p_title, new_cites in paper_citations.items():
            p_norm = normalize_title(p_title)
            if len(p_norm) >= 12 and p_norm in block_norm and new_cites > old_cites:
                new_block = block.replace(
                    f"<b>({old_cites} citations)</b>",
                    f"<b>({new_cites} citations)</b>",
                    1,
                )
                updated = updated.replace(block, new_block, 1)
                changes.append(
                    f"Updated citation badge for *{p_title}*: `{old_cites}` → `{new_cites}`"
                )
                break

    return updated, changes


def update_github_star_badges(
    html_text: str, repo_stats: Dict[str, Dict[str, object]]
) -> Tuple[str, List[str]]:
    """Update GitHub star counts for DataArc-SynData-Toolkit if stars grew."""
    changes: List[str] = []
    updated = html_text

    toolkit = repo_stats.get("DataArcTech/DataArc-SynData-Toolkit")
    if not toolkit:
        return updated, changes

    stars = int(toolkit.get("stars", 0))
    if stars < 1000:
        return updated, changes

    new_label = format_stars_compact(stars)
    # Match publication badge: [<a href="https://github.com/DataArcTech/DataArc-SynData-Toolkit">GitHub</a>] <b>(1k+ stars)</b>
    pub_pat = re.compile(
        r'(DataArc-SynData-Toolkit">GitHub</a>\]\s*<b>\()([^)]+?)(\s+stars\)</b>)'
    )
    m_pub = pub_pat.search(updated)
    if m_pub and m_pub.group(2).strip() != new_label:
        updated = pub_pat.sub(rf"\g<1>{new_label}\g<3>", updated, count=1)
        changes.append(
            f"Updated DataArc SynData Toolkit GitHub stars in Publications: `{m_pub.group(2)}` → `{new_label}` ({stars} exact)"
        )

    # Match news item: DataArc SynData Toolkit ... (1k+ stars)
    news_pat = re.compile(
        r'(DataArc-SynData-Toolkit">DataArc SynData Toolkit</a>[^(]*?\()([^)]+?)(\s+stars\))'
    )
    m_news = news_pat.search(updated)
    if m_news and m_news.group(2).strip() != new_label:
        updated = news_pat.sub(rf"\g<1>{new_label}\g<3>", updated, count=1)
        changes.append(
            f"Updated DataArc SynData Toolkit GitHub stars in News: `{m_news.group(2)}` → `{new_label}`"
        )

    return updated, changes


def insert_publications(
    html_text: str, new_pubs: List[PublicationEntry]
) -> Tuple[str, List[str], List[str]]:
    """Insert new publications into the Selected Publication List (deduplicated)."""
    existing_texts = extract_existing_publications(html_text)
    existing_norms = [normalize_title(t) for t in existing_texts]

    changes: List[str] = []
    skipped: List[str] = []
    updated = html_text

    for pub in new_pubs:
        pub_norm = normalize_title(pub.title)
        if not pub_norm:
            continue
        if any(pub_norm in ex or titles_match(pub.title, ex) for ex in existing_norms):
            skipped.append(f"Publication already exists: {pub.title}")
            continue

        authors_html = bold_author_name(pub.authors)
        if authors_html and not authors_html.endswith("."):
            authors_html += "."
        title_safe = html_lib.escape(pub.title.rstrip("."))
        venue_safe = html_lib.escape(strip_findings_label(pub.venue_full).rstrip("."))

        links: List[str] = []
        if pub.pdf_url:
            links.append(f'[<a href="{html_lib.escape(pub.pdf_url)}">PDF</a>]')
        else:
            links.append('[<a href="#">PDF</a>]')
        if pub.code_url:
            links.append(f'[<a href="{html_lib.escape(pub.code_url)}">Code</a>]')
        badge = f" <b>{html_lib.escape(pub.extra_badge)}</b>" if pub.extra_badge else ""

        block = (
            f'\n        <div class="publication-item">\n'
            f"          <li>\n"
            f"            {authors_html}\n"
            f"            {title_safe}.\n"
            f"            In <i>{venue_safe}.</i> \n"
            f"            {' '.join(links)}{badge}\n"
            f"          </li>\n"
            f"        </div>\n"
        )

        # Insert under the first publication-year header (e.g. 2025-2026) or create a new year header if year >= 2027
        target_marker = '<div class="publication-year">2025-2026</div>'
        if pub.year >= 2027:
            year_header = f'<div class="publication-year">{pub.year}</div>'
            if year_header in updated:
                updated = updated.replace(year_header, year_header + block, 1)
            elif target_marker in updated:
                updated = updated.replace(
                    target_marker,
                    f"{year_header}{block}\n        {target_marker}",
                    1,
                )
        elif target_marker in updated:
            updated = updated.replace(target_marker, target_marker + block, 1)
        else:
            skipped.append(f"Could not find publication insertion marker for: {pub.title}")
            continue

        existing_norms.append(pub_norm)
        changes.append(f"Added publication: **{pub.title}** ({pub.venue_full})")

    return updated, changes, skipped


def insert_news_items(
    html_text: str, new_items: List[NewsEntry]
) -> Tuple[str, List[str], List[str]]:
    """Insert new News items into .news-container in reverse-chronological order."""
    existing_texts = extract_existing_news(html_text)
    existing_norms = [normalize_title(t) for t in existing_texts]

    changes: List[str] = []
    skipped: List[str] = []
    updated = html_text

    # Sort oldest-first so inserting at top of .news-container leaves newest at the very top
    sorted_items = sorted(new_items, key=lambda n: n.date)

    marker = '<div class="news-container">'
    if marker not in updated:
        return updated, changes, ["Could not find .news-container in index.html"]

    for item in sorted_items:
        plain = BeautifulSoup(item.html_text, "html.parser").get_text(" ", strip=True)
        norm = normalize_title(plain)
        if not norm:
            continue
        if any(norm in ex or ex in norm or titles_match(plain, ex) for ex in existing_norms):
            skipped.append(f"News item already exists: {plain[:80]}")
            continue

        date_safe = html_lib.escape(item.date.strip("[]"))
        block = (
            f'\n          <div class="news-item">\n'
            f'            <span class="news-date">[{date_safe}]</span> {item.html_text}\n'
            f"          </div>\n"
        )
        updated = updated.replace(marker, marker + block, 1)
        existing_norms.append(norm)
        changes.append(f"Added news `[{date_safe}]`: {plain}")

    return updated, changes, skipped
