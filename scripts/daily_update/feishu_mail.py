"""Feishu Open Platform Mail API v1 client for detecting paper acceptance emails."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

import requests
from bs4 import BeautifulSoup

from .config import Config
from .llm_client import LLMClient

logger = logging.getLogger(__name__)

# Pre-filter keywords to avoid sending irrelevant emails to the LLM
ACCEPTANCE_KEYWORDS = [
    "accepted",
    "acceptance",
    "congratulations",
    "camera-ready",
    "camera ready",
    "decision notification",
    "paper decision",
    "openreview",
    "easychair",
    "cmt3",
    "hotcrp",
    "录用",
    "接收通知",
    "录取通知",
    "论文录用",
    "area chair",
    "program committee",
    "pc member",
    "senior pc",
    "meta-reviewer",
]

VENUE_KEYWORDS = [
    "iclr",
    "neurips",
    "nips",
    "icml",
    "acl",
    "emnlp",
    "naacl",
    "eacl",
    "www",
    "thewebconf",
    "aaai",
    "ijcai",
    "kdd",
    "sigir",
    "cvpr",
    "iccv",
    "eccv",
    "tkde",
    "tnnls",
    "taslp",
    "log",
    "the innovation",
    "findings",
]


@dataclass
class MailMessage:
    message_id: str
    subject: str
    sender: str
    date_str: str
    body_text: str


@dataclass
class AcceptedPaperNotice:
    message_id: str
    title: str
    short_title: str
    authors: str
    venue_full: str
    venue_short: str
    venue_url: str
    presentation_type: str
    year: int
    news_month: str
    paper_url: str
    confidence: float
    summary: str = ""


def _decode_base64url(data: str) -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("utf-8")).decode(
            "utf-8", errors="replace"
        )
    except Exception:
        return ""


def _html_to_text(html: str) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    return soup.get_text("\n", strip=True)


def _is_candidate_acceptance_email(subject: str, sender: str, body: str) -> bool:
    haystack = f"{subject}\n{sender}\n{body[:2000]}".lower()
    has_accept = any(kw in haystack for kw in ACCEPTANCE_KEYWORDS)
    has_venue_or_paper = any(kw in haystack for kw in VENUE_KEYWORDS) or (
        "paper" in haystack
        or "manuscript" in haystack
        or "submission" in haystack
        or "论文" in haystack
    )
    return has_accept and has_venue_or_paper


def _fallback_rule_parse(msg: MailMessage) -> Optional[AcceptedPaperNotice]:
    """Conservative rule-based fallback when no LLM API key is configured."""
    text = f"{msg.subject}\n{msg.body_text}"
    lower = text.lower()
    if "accept" not in lower and "录用" not in lower:
        return None
    if any(neg in lower for neg in ("not accepted", "unfortunately", "regret to inform", "rejected")):
        return None

    # Try to find a quoted paper title
    title_match = re.search(
        r'(?:paper|title|submission)\s*[:：]?\s*[“"\']([^"”\'\n]{10,200})[”"\']',
        text,
        re.IGNORECASE,
    )
    if not title_match:
        return None
    title = title_match.group(1).strip()

    venue_short = ""
    for v in ("ICLR", "NeurIPS", "ICML", "ACL", "EMNLP", "NAACL", "EACL", "WWW", "AAAI", "KDD", "SIGIR", "TKDE", "LoG"):
        if re.search(rf"\b{v}\b", text, re.IGNORECASE):
            year_match = re.search(r"202[4-9]", text)
            yr_short = year_match.group(0)[-2:] if year_match else str(datetime.now().year)[-2:]
            venue_short = f"{v}'{yr_short}"
            break

    now = datetime.now()
    return AcceptedPaperNotice(
        message_id=msg.message_id,
        title=title,
        short_title=title.split(":")[0].strip(),
        authors="",
        venue_full=venue_short or "International Conference",
        venue_short=venue_short or "Conference",
        venue_url="",
        presentation_type="Oral" if "oral" in lower else ("Findings" if "findings" in lower else ""),
        year=now.year,
        news_month=now.strftime("%Y.%m"),
        paper_url="",
        confidence=0.65,
        summary=f"Rule-extracted from email: {msg.subject}",
    )


class FeishuMailClient:
    """Client for Feishu Open Platform Mail API v1 (custom app tenant_access_token)."""

    def __init__(self, config: Config, timeout: int = 25) -> None:
        self.config = config
        self.timeout = timeout
        self._tenant_token: Optional[str] = None

    def _get_tenant_access_token(self) -> str:
        if self._tenant_token:
            return self._tenant_token
        url = f"{self.config.feishu_base_url}/open-apis/auth/v3/tenant_access_token/internal"
        resp = requests.post(
            url,
            json={
                "app_id": self.config.feishu_app_id,
                "app_secret": self.config.feishu_app_secret,
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(
                f"Feishu auth failed (code={data.get('code')}): {data.get('msg')}"
            )
        self._tenant_token = data["tenant_access_token"]
        return self._tenant_token

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self._get_tenant_access_token()}",
            "Content-Type": "application/json; charset=utf-8",
        }

    def list_message_ids(self, max_messages: int = 40) -> List[str]:
        """List recent message IDs in the user's INBOX."""
        mailbox = self.config.feishu_user_mailbox_id
        url = (
            f"{self.config.feishu_base_url}/open-apis/mail/v1/"
            f"user_mailboxes/{mailbox}/messages"
        )
        ids: List[str] = []
        page_token: Optional[str] = None

        while len(ids) < max_messages:
            page_size = min(20, max_messages - len(ids))
            params: Dict[str, Any] = {
                "page_size": page_size,
                "folder_id": "INBOX",
            }
            if page_token:
                params["page_token"] = page_token

            resp = requests.get(
                url, headers=self._headers(), params=params, timeout=self.timeout
            )
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("code") != 0:
                raise RuntimeError(
                    f"Feishu list messages failed (code={payload.get('code')}): {payload.get('msg')}"
                )
            data = payload.get("data", {})
            items = data.get("items", [])
            ids.extend(items)
            if not data.get("has_more") or not data.get("page_token"):
                break
            page_token = data["page_token"]

        return ids

    def get_message(self, message_id: str) -> Optional[MailMessage]:
        """Fetch full details of a single Feishu email message."""
        mailbox = self.config.feishu_user_mailbox_id
        url = (
            f"{self.config.feishu_base_url}/open-apis/mail/v1/"
            f"user_mailboxes/{mailbox}/messages/{message_id}"
        )
        resp = requests.get(url, headers=self._headers(), timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") != 0:
            logger.warning(
                "Feishu get message %s failed: %s", message_id, payload.get("msg")
            )
            return None

        msg = payload.get("data", {}).get("message", {})
        subject = msg.get("subject", "")
        head_from = msg.get("head_from", {})
        sender = f"{head_from.get('name', '')} <{head_from.get('mail_address', '')}>".strip()

        internal_ts = msg.get("internal_date")
        if internal_ts:
            try:
                dt = datetime.fromtimestamp(int(internal_ts) / 1000.0, tz=timezone.utc)
                date_str = dt.strftime("%Y-%m-%d")
            except Exception:
                date_str = str(internal_ts)
        else:
            date_str = datetime.now().strftime("%Y-%m-%d")

        plain = _decode_base64url(msg.get("body_plain_text", ""))
        if not plain:
            plain = _html_to_text(_decode_base64url(msg.get("body_html", "")))

        return MailMessage(
            message_id=message_id,
            subject=subject,
            sender=sender,
            date_str=date_str,
            body_text=plain,
        )


def _find_lark_cli() -> Optional[str]:
    """Locate lark-cli binary (checking ~/.local/node/bin and standard PATH)."""
    candidates = [
        os.path.expanduser("~/.local/node/bin/lark-cli"),
        "/opt/homebrew/bin/lark-cli",
        "/usr/local/bin/lark-cli",
    ]
    for path in candidates:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return shutil.which("lark-cli")


class LarkCLIMailClient:
    """Feishu Mail client backed by the locally authenticated `lark-cli`."""

    def __init__(self, config: Config, binary_path: str, timeout: int = 25) -> None:
        self.config = config
        self.binary_path = binary_path
        self.timeout = timeout

    def _run_api(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        env = os.environ.copy()
        node_bin = os.path.dirname(self.binary_path)
        env["PATH"] = f"{node_bin}:{env.get('PATH', '')}"

        cmd = [self.binary_path, "api", "GET", path, "--as", "bot"]
        if params:
            cmd.extend(["--params", json.dumps(params)])

        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=self.timeout, env=env
        )
        out = proc.stdout.strip()
        if not out:
            raise RuntimeError(proc.stderr.strip() or f"lark-cli exited with {proc.returncode}")
        data = json.loads(out)
        if data.get("ok") is False:
            err = data.get("error", {})
            raise RuntimeError(
                f"lark-cli error ({err.get('code', '')}): {err.get('message', '')}"
            )
        return data

    def list_message_ids(self, max_messages: int = 40) -> List[str]:
        mailbox = self.config.feishu_user_mailbox_id
        path = f"/open-apis/mail/v1/user_mailboxes/{mailbox}/messages"
        ids: List[str] = []
        page_token: Optional[str] = None

        while len(ids) < max_messages:
            page_size = min(20, max_messages - len(ids))
            params: Dict[str, Any] = {"page_size": page_size, "folder_id": "INBOX"}
            if page_token:
                params["page_token"] = page_token
            payload = self._run_api(path, params=params)
            data = payload.get("data", {})
            ids.extend(data.get("items", []))
            if not data.get("has_more") or not data.get("page_token"):
                break
            page_token = data["page_token"]
        return ids

    def get_message(self, message_id: str) -> Optional[MailMessage]:
        mailbox = self.config.feishu_user_mailbox_id
        path = f"/open-apis/mail/v1/user_mailboxes/{mailbox}/messages/{message_id}"
        payload = self._run_api(path)
        msg = payload.get("data", {}).get("message", {})
        if not msg:
            return None

        subject = msg.get("subject", "")
        head_from = msg.get("head_from", {})
        sender = f"{head_from.get('name', '')} <{head_from.get('mail_address', '')}>".strip()
        internal_ts = msg.get("internal_date")
        if internal_ts:
            try:
                dt = datetime.fromtimestamp(int(internal_ts) / 1000.0, tz=timezone.utc)
                date_str = dt.strftime("%Y-%m-%d")
            except Exception:
                date_str = str(internal_ts)
        else:
            date_str = datetime.now().strftime("%Y-%m-%d")

        plain = _decode_base64url(msg.get("body_plain_text", ""))
        if not plain:
            plain = _html_to_text(_decode_base64url(msg.get("body_html", "")))

        return MailMessage(
            message_id=message_id,
            subject=subject,
            sender=sender,
            date_str=date_str,
            body_text=plain,
        )


def fetch_acceptance_notices(
    config: Config,
    llm: LLMClient,
    processed_ids: Set[str],
) -> tuple[List[AcceptedPaperNotice], List[str], str]:
    """Scan Feishu Mail for new paper acceptance emails.

    Uses direct Feishu Open API when FEISHU_APP_ID/SECRET are set, otherwise
    automatically falls back to the locally authenticated `lark-cli`.
    """
    client: Any
    if config.has_feishu:
        client = FeishuMailClient(config)
    else:
        lark_bin = _find_lark_cli()
        if not lark_bin:
            return (
                [],
                [],
                "Feishu Mail skipped (neither FEISHU_APP_ID/SECRET nor lark-cli found).",
            )
        client = LarkCLIMailClient(config, lark_bin)
    notices: List[AcceptedPaperNotice] = []
    scanned_ids: List[str] = []

    try:
        message_ids = client.list_message_ids(max_messages=config.feishu_max_messages)
    except Exception as exc:
        logger.warning("Feishu Mail list failed: %s", exc)
        return [], [], f"Feishu Mail error: {exc}"

    new_ids = [mid for mid in message_ids if mid not in processed_ids]
    logger.info(
        "Feishu Mail: %d recent messages, %d unprocessed.",
        len(message_ids),
        len(new_ids),
    )

    for mid in new_ids:
        try:
            msg = client.get_message(mid)
            scanned_ids.append(mid)
            if msg is None:
                continue
            if not _is_candidate_acceptance_email(msg.subject, msg.sender, msg.body_text):
                continue

            logger.info("Analyzing candidate acceptance email: %s", msg.subject)
            if llm.enabled:
                parsed = llm.parse_acceptance_email(
                    msg.subject, msg.sender, msg.date_str, msg.body_text
                )
                if (
                    parsed
                    and parsed.get("is_acceptance")
                    and float(parsed.get("confidence", 0)) >= 0.7
                    and parsed.get("title")
                ):
                    notices.append(
                        AcceptedPaperNotice(
                            message_id=mid,
                            title=parsed["title"].strip(),
                            short_title=(
                                parsed.get("short_title")
                                or parsed["title"].split(":")[0]
                            ).strip(),
                            authors=parsed.get("authors", "").strip(),
                            venue_full=parsed.get("venue_full", "").strip()
                            or parsed.get("venue_short", "").strip(),
                            venue_short=parsed.get("venue_short", "").strip(),
                            venue_url=parsed.get("venue_url", "").strip(),
                            presentation_type=parsed.get(
                                "presentation_type", ""
                            ).strip(),
                            year=int(parsed.get("year") or datetime.now().year),
                            news_month=parsed.get("news_month")
                            or msg.date_str[:7].replace("-", "."),
                            paper_url=parsed.get("paper_url", "").strip(),
                            confidence=float(parsed.get("confidence", 0.8)),
                            summary=parsed.get("summary", "").strip(),
                        )
                    )
            else:
                rule_res = _fallback_rule_parse(msg)
                if rule_res:
                    notices.append(rule_res)
        except Exception as exc:
            logger.warning("Error processing Feishu message %s: %s", mid, exc)

    return notices, scanned_ids, f"Scanned {len(scanned_ids)} new Feishu emails; found {len(notices)} acceptance(s)."
