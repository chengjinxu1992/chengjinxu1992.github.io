"""Configuration management for the daily homepage updater."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


REPO_ROOT = Path(__file__).resolve().parents[2]
INDEX_HTML_PATH = REPO_ROOT / "index.html"
STATE_FILE_PATH = REPO_ROOT / "data" / "state.json"


@dataclass
class Config:
    # Author & identity
    author_name_en: str = "Chengjin Xu"
    author_name_zh: str = "徐铖晋"
    company_name_zh: str = "数创弧光"
    company_name_en: str = "DataArc"
    google_scholar_id: str = "sIts5VgAAAAJ"
    github_org: str = "DataArcTech"
    tracked_repos: List[str] = field(
        default_factory=lambda: ["DataArcTech/DataArc-SynData-Toolkit"]
    )

    # Paths
    index_html_path: Path = INDEX_HTML_PATH
    state_file_path: Path = STATE_FILE_PATH

    # Feishu Open Platform Mail API
    feishu_app_id: str = ""
    feishu_app_secret: str = ""
    feishu_user_mailbox_id: str = "xuchengjin@dataarctech.com"
    feishu_base_url: str = "https://open.feishu.cn"
    feishu_max_messages: int = 40

    # LLM API (OpenAI-compatible or Gemini)
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Optional third-party APIs
    serpapi_key: str = ""
    semantic_scholar_api_key: str = ""
    tavily_api_key: str = ""
    github_token: str = ""

    # News search queries
    news_queries: List[str] = field(
        default_factory=lambda: [
            '"徐铖晋"',
            '"数创弧光"',
            '"DataArc" "Chengjin Xu"',
            '"数创弧光" OR "DataArcTech"',
        ]
    )

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Config":
        if load_dotenv is not None:
            candidate = env_file or (REPO_ROOT / ".env")
            if candidate.exists():
                load_dotenv(candidate)

        return cls(
            feishu_app_id=os.getenv("FEISHU_APP_ID", "").strip(),
            feishu_app_secret=os.getenv("FEISHU_APP_SECRET", "").strip(),
            feishu_user_mailbox_id=os.getenv(
                "FEISHU_USER_MAILBOX_ID", "xuchengjin@dataarctech.com"
            ).strip(),
            feishu_base_url=os.getenv(
                "FEISHU_BASE_URL", "https://open.feishu.cn"
            ).rstrip("/"),
            feishu_max_messages=int(os.getenv("FEISHU_MAX_MESSAGES", "40")),
            llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
            llm_base_url=os.getenv(
                "LLM_BASE_URL", "https://api.openai.com/v1"
            ).rstrip("/"),
            llm_model=os.getenv("LLM_MODEL", "gpt-4o-mini").strip(),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
            serpapi_key=os.getenv("SERPAPI_KEY", "").strip(),
            semantic_scholar_api_key=os.getenv(
                "SEMANTIC_SCHOLAR_API_KEY", ""
            ).strip(),
            tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
            github_token=os.getenv("GITHUB_TOKEN", "").strip(),
        )

    @property
    def has_feishu(self) -> bool:
        return bool(
            self.feishu_app_id
            and self.feishu_app_secret
            and self.feishu_user_mailbox_id
        )

    @property
    def has_llm(self) -> bool:
        return bool(self.llm_api_key or self.gemini_api_key)
