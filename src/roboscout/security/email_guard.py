"""Verbatim recruitment email extraction & anti-hallucination guard."""

from __future__ import annotations

import re
from typing import List, Optional, Set
from urllib.parse import unquote

from bs4 import BeautifulSoup

from roboscout.schemas import VerifiedEmailContact

_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+\-])([A-Za-z0-9][A-Za-z0-9._%+\-]{0,63}@[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9\-]{2,})+)(?![A-Za-z0-9._%+\-])"
)

_BLOCKED_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "domain.com",
    "email.com",
    "yoursite.com",
    "sentry.io",
    "sentry.wixpress.com",
    "w3.org",
    "schema.org",
    "wix.com",
    "placeholder.com",
}

_BLOCKED_LOCAL_PREFIXES = (
    "noreply",
    "no-reply",
    "donotreply",
    "do-not-reply",
    "postmaster",
    "abuse",
    "privacy",
    "dpo",
    "security",
    "webmaster",
    "accessibility",
    "billing",
    "sales",
    "press",
    "media",
    "legal",
)

_IMAGE_EXT_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")


def is_valid_published_email(email: str, candidate_email: Optional[str] = None) -> bool:
    """Filter out malformed, trap, image-filename, or non-recruitment system addresses."""
    if not email:
        return False
    norm = email.strip().lower()
    if not _EMAIL_RE.fullmatch(norm):
        return False
    if candidate_email and norm == candidate_email.strip().lower():
        return False
    if norm.endswith(_IMAGE_EXT_SUFFIXES):
        return False
    local, domain = norm.split("@", 1)
    if domain in _BLOCKED_DOMAINS or domain.endswith(".example.com"):
        return False
    if any(local == prefix or local.startswith(prefix + ".") or local.startswith(prefix + "-") for prefix in _BLOCKED_LOCAL_PREFIXES):
        return False
    return True


def _extract_snippet(text: str, target: str, radius: int = 80) -> str:
    idx = text.lower().find(target.lower())
    if idx == -1:
        return target
    start = max(0, idx - radius)
    end = min(len(text), idx + len(target) + radius)
    return " ".join(text[start:end].split())


def extract_verified_emails(
    source_url: str,
    plain_text: str,
    raw_html: Optional[str] = None,
    candidate_email: Optional[str] = None,
) -> List[VerifiedEmailContact]:
    """Extract ONLY emails explicitly present verbatim in plain_text or mailto: links.

    Every returned contact records its exact source_url and verbatim evidence snippet.
    Never guesses, constructs, or infers email addresses from names/domains.
    """
    seen: Set[str] = set()
    results: List[VerifiedEmailContact] = []

    # 1. Explicit mailto: links in HTML
    if raw_html:
        soup = BeautifulSoup(raw_html, "lxml")
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            if not href.lower().startswith("mailto:"):
                continue
            raw_addr = unquote(href[7:].split("?", 1)[0]).strip()
            for part in re.split(r"[;,]", raw_addr):
                email = part.strip().lower()
                if email in seen or not is_valid_published_email(email, candidate_email):
                    continue
                link_text = " ".join(anchor.get_text(" ", strip=True).split())
                snippet = f"mailto:{email}" + (f" ({link_text[:100]})" if link_text else "")
                results.append(
                    VerifiedEmailContact(
                        email=email,
                        source_url=source_url,
                        evidence_snippet=snippet,
                        extraction_method="mailto_link",
                    )
                )
                seen.add(email)

    # 2. Verbatim emails in normalized text
    if plain_text:
        for match in _EMAIL_RE.finditer(plain_text):
            email = match.group(1).strip().lower()
            if email in seen or not is_valid_published_email(email, candidate_email):
                continue
            results.append(
                VerifiedEmailContact(
                    email=email,
                    source_url=source_url,
                    evidence_snippet=_extract_snippet(plain_text, match.group(1)),
                    extraction_method="verbatim_text",
                )
            )
            seen.add(email)

    return results
