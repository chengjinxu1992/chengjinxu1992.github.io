"""Unit tests for the daily homepage update pipeline (no network required)."""

from __future__ import annotations

import base64
import unittest
from pathlib import Path

from scripts.daily_update.feishu_mail import (
    _decode_base64url,
    _is_candidate_acceptance_email,
)
from scripts.daily_update.html_updater import (
    NewsEntry,
    PublicationEntry,
    extract_existing_news,
    extract_existing_publications,
    insert_news_items,
    insert_publications,
    update_github_star_badges,
    update_paper_citation_badges,
    update_scholar_metrics,
)
from scripts.daily_update.paper_enricher import titles_match

INDEX_PATH = Path(__file__).resolve().parents[2] / "index.html"


class TestHomepageUpdater(unittest.TestCase):
    def setUp(self) -> None:
        self.html = INDEX_PATH.read_text(encoding="utf-8")

    def test_extract_existing_items(self) -> None:
        pubs = extract_existing_publications(self.html)
        news = extract_existing_news(self.html)
        self.assertGreaterEqual(len(pubs), 15)
        self.assertGreaterEqual(len(news), 10)

    def test_update_scholar_metrics_only_increases(self) -> None:
        # Lower numbers should not overwrite existing stats
        same_html, changes = update_scholar_metrics(
            self.html, citations=3500, h_index=20, i10_index=30, total_papers=45
        )
        self.assertEqual(changes, [])
        self.assertEqual(same_html, self.html)

        # Higher numbers should update hero cards and intro paragraph
        new_html, changes = update_scholar_metrics(
            self.html, citations=8520, h_index=35, i10_index=55, total_papers=83
        )
        self.assertGreaterEqual(len(changes), 4)
        self.assertIn('<span class="stat-number">80+</span>', new_html)
        self.assertIn('<span class="stat-number">8500+</span>', new_html)
        self.assertIn('<span class="stat-number">35</span>', new_html)
        self.assertIn('<span class="stat-number">55</span>', new_html)
        self.assertIn("published over <strong>80 papers</strong>", new_html)
        self.assertIn("with more than <strong>8,500 citations</strong>", new_html)
        self.assertIn("Google Scholar, h-index: 35, i10-index: 55", new_html)

    def test_update_paper_citation_badges(self) -> None:
        new_html, changes = update_paper_citation_badges(
            self.html, {"A Survey on LLM-as-a-Judge": 3520}
        )
        self.assertEqual(len(changes), 1)
        self.assertIn("<b>(3520 citations)</b>", new_html)

    def test_update_github_stars(self) -> None:
        new_html, changes = update_github_star_badges(
            self.html,
            {"DataArcTech/DataArc-SynData-Toolkit": {"stars": 2450}},
        )
        self.assertEqual(len(changes), 2)
        self.assertIn("<b>(2.4k+ stars)</b>", new_html)
        self.assertIn("(2.4k+ stars).", new_html)

    def test_insert_publications_and_deduplicate(self) -> None:
        existing_pub = PublicationEntry(
            title="Think-on-Graph 2.0: Deep and Faithful Large Language Model Reasoning with Knowledge-guided Retrieval Augmented Generation",
            authors="Shengjie Ma, Chengjin Xu",
            venue_full="ICLR'25",
            year=2025,
        )
        brand_new_pub = PublicationEntry(
            title="GraphSynth: Scalable Synthetic Data Reasoning for Foundation Models",
            authors="Chengjin Xu, Jian Guo",
            venue_full="Proceedings of ICLR 2027 (ICLR'27)",
            year=2027,
            pdf_url="https://arxiv.org/abs/2701.00001",
            extra_badge="(Oral Paper)",
        )
        new_html, changes, skipped = insert_publications(
            self.html, [existing_pub, brand_new_pub]
        )
        self.assertEqual(len(changes), 1)
        self.assertEqual(len(skipped), 1)
        self.assertIn('<div class="publication-year">2027</div>', new_html)
        self.assertIn("<b>Chengjin Xu</b>, Jian Guo.", new_html)
        self.assertIn("<b>(Oral Paper)</b>", new_html)

    def test_insert_news_and_deduplicate(self) -> None:
        dup_news = NewsEntry(
            date="2026.01",
            html_text='We released <a href="https://github.com/DataArcTech/DataArc-SynData-Toolkit">DataArc SynData Toolkit</a>, an open-source synthetic data generation platform (1.7k+ stars).',
        )
        fresh_news = NewsEntry(
            date="2026.12",
            html_text='DataArc Technology (数创弧光) launched <a href="https://dataarctech.com">DataArc Cloud 2.0</a>.',
        )
        new_html, changes, skipped = insert_news_items(
            self.html, [dup_news, fresh_news]
        )
        self.assertEqual(len(changes), 1)
        self.assertEqual(len(skipped), 1)
        self.assertIn('<span class="news-date">[2026.12]</span>', new_html)

    def test_feishu_helpers_and_title_matching(self) -> None:
        raw = "Congratulations! Your paper was accepted to ACL 2026."
        encoded = base64.urlsafe_b64encode(raw.encode("utf-8")).decode("utf-8").rstrip("=")
        self.assertEqual(_decode_base64url(encoded), raw)

        self.assertTrue(
            _is_candidate_acceptance_email(
                "ICLR 2027 Decision Notification",
                "OpenReview <noreply@openreview.net>",
                "Congratulations, your paper has been accepted as an Oral presentation!",
            )
        )
        self.assertFalse(
            _is_candidate_acceptance_email(
                "Weekly Team Lunch",
                "hr@dataarctech.com",
                "Let's grab lunch at 12pm.",
            )
        )
        self.assertTrue(
            titles_match(
                "Think-on-Graph 2.0: Deep and Faithful LLM Reasoning",
                "Think-on-Graph 2.0: Deep and Faithful LLM Reasoning.",
            )
        )


if __name__ == "__main__":
    unittest.main()
