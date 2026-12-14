"""Unified LLM client supporting OpenAI-compatible APIs and native Gemini API."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

import requests

from .config import Config

logger = logging.getLogger(__name__)


def _extract_json_block(text: str) -> Any:
    """Extract JSON object/array from an LLM response (handling markdown fences)."""
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return json.loads(cleaned)


class LLMClient:
    """Thin wrapper over OpenAI-compatible chat completions or Gemini generateContent."""

    def __init__(self, config: Config, timeout: int = 60) -> None:
        self.config = config
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return self.config.has_llm

    def complete_json(
        self, system_prompt: str, user_prompt: str, temperature: float = 0.1
    ) -> Optional[Any]:
        """Call the configured LLM and parse the returned JSON."""
        if not self.enabled:
            logger.info("No LLM API key configured; skipping LLM call.")
            return None

        try:
            if self.config.llm_api_key:
                raw = self._call_openai_compat(system_prompt, user_prompt, temperature)
            else:
                raw = self._call_gemini(system_prompt, user_prompt, temperature)
            if not raw:
                return None
            return _extract_json_block(raw)
        except Exception as exc:
            logger.warning("LLM call or JSON parsing failed: %s", exc)
            return None

    def _call_openai_compat(
        self, system_prompt: str, user_prompt: str, temperature: float
    ) -> str:
        url = f"{self.config.llm_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": self.config.llm_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    def _call_gemini(
        self, system_prompt: str, user_prompt: str, temperature: float
    ) -> str:
        model = self.config.gemini_model
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )
        params = {"key": self.config.gemini_api_key}
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
            },
        }
        resp = requests.post(
            url, params=params, json=payload, timeout=self.timeout
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates", [])
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts)

    def parse_acceptance_email(
        self, subject: str, sender: str, date_str: str, body: str
    ) -> Optional[Dict[str, Any]]:
        """Extract structured paper acceptance information from an email."""
        system_prompt = (
            "You are an academic assistant for Chengjin Xu (徐铖晋), "
            "Co-founder & CTO of DataArc Tech. Ltd. (数创弧光) and AI researcher. "
            "Determine whether the given email is an official paper acceptance notification "
            "(conference or journal acceptance) for a paper authored by Chengjin Xu. "
            "Return ONLY a JSON object with keys:\n"
            "  is_acceptance: boolean,\n"
            "  confidence: number (0.0 to 1.0),\n"
            "  title: string (exact paper title, empty if not acceptance),\n"
            "  authors: string (comma-separated author names if present, else empty),\n"
            "  venue_full: string (e.g. 'the 14th International Conference on Learning Representations (ICLR\\'26)'; NEVER include 'Findings'),\n"
            "  venue_short: string (e.g. \"ICLR'26\", \"ACL'26\", \"NeurIPS'26\"; NEVER include 'Findings'),\n"
            "  venue_url: string (official conference/journal URL if known or in email, else empty),\n"
            "  presentation_type: string (e.g. 'Oral', 'Spotlight', 'Poster', or ''; NEVER 'Findings'),\n"
            "  year: integer (publication year, e.g. 2026),\n"
            "  news_month: string (YYYY.MM based on email date),\n"
            "  paper_url: string (arXiv/OpenReview/PDF URL if mentioned, else empty),\n"
            "  short_title: string (concise display title for the News section),\n"
            "  summary: string (1-sentence summary of the acceptance)."
        )
        user_prompt = (
            f"Email Subject: {subject}\n"
            f"From: {sender}\n"
            f"Date: {date_str}\n\n"
            f"Body:\n{body[:6000]}"
        )
        result = self.complete_json(system_prompt, user_prompt)
        if isinstance(result, dict):
            return result
        return None

    def filter_and_format_news(
        self,
        candidates: List[Dict[str, Any]],
        existing_news_texts: List[str],
    ) -> List[Dict[str, Any]]:
        """Filter raw news candidates for high-signal personal & DataArc company news."""
        if not candidates:
            return []

        system_prompt = (
            "You curate the News section of Chengjin Xu's (徐铖晋) personal academic homepage. "
            "Chengjin Xu is Co-founder & CTO of DataArc Tech. Ltd. (数创弧光 / DataArcTech) "
            "and AI Financial Research Scientist at IDEA (GBA).\n"
            "Given candidate news articles/events and the existing News items already on the homepage, "
            "select ONLY genuinely important, verified news about Chengjin Xu personally or "
            "DataArc Tech. Ltd. (数创弧光) — such as funding rounds, major product/open-source releases, "
            "awards/honors, keynote talks, major partnerships, or reputable media coverage.\n"
            "STRICT RULES:\n"
            "1. Reject unrelated people with similar names or unrelated companies.\n"
            "2. Reject duplicates of existing homepage news items.\n"
            "3. Reject low-signal spam, reposts, or job-listing aggregators.\n"
            "4. Format each accepted item in concise, professional English matching the homepage style, e.g.:\n"
            "   'DataArc Technology (数创弧光) announced ...'\n"
            "Return ONLY a JSON array of objects (return [] if nothing qualifies), each with:\n"
            "  date: string ('YYYY.MM'),\n"
            "  html_text: string (concise English sentence with safe <a href=\"...\"> links, NO surrounding <div/span>),\n"
            "  source_url: string,\n"
            "  category: string ('personal' | 'company' | 'open_source'),\n"
            "  reason: string (brief justification for the PR reviewer)."
        )
        user_prompt = json.dumps(
            {
                "existing_news": existing_news_texts[:25],
                "candidates": candidates[:30],
            },
            ensure_ascii=False,
            indent=2,
        )
        result = self.complete_json(system_prompt, user_prompt)
        if isinstance(result, list):
            return [item for item in result if isinstance(item, dict)]
        return []
