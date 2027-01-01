"""Secret and API-key redaction for logs."""

from __future__ import annotations

import logging
import re
from typing import Tuple

_REDACTION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    # Google / Gemini API keys
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    # Tavily API keys
    re.compile(r"tvly-[0-9A-Za-z\-_]{16,}"),
    # Bearer tokens & OAuth tokens
    re.compile(r"(Bearer\s+)[0-9A-Za-z\-_\.=]{16,}", re.IGNORECASE),
    re.compile(r"(ya29\.[0-9A-Za-z\-_]{20,})"),
    # Generic key/secret assignments
    re.compile(
        r"((?:api[_-]?key|client[_-]?secret|refresh[_-]?token|access[_-]?token|password)\s*[=:]\s*['\"]?)([^'\"\s,&}]{8,})",
        re.IGNORECASE,
    ),
)


def redact_secrets(text: str) -> str:
    """Replace recognizable API keys, OAuth tokens, and secrets with [REDACTED]."""
    if not text:
        return text
    result = text
    result = _REDACTION_PATTERNS[0].sub("[REDACTED_GEMINI_KEY]", result)
    result = _REDACTION_PATTERNS[1].sub("[REDACTED_TAVILY_KEY]", result)
    result = _REDACTION_PATTERNS[2].sub(r"\1[REDACTED_TOKEN]", result)
    result = _REDACTION_PATTERNS[3].sub("[REDACTED_OAUTH_TOKEN]", result)
    result = _REDACTION_PATTERNS[4].sub(r"\1[REDACTED]", result)
    return result


class SecretRedactionFilter(logging.Filter):
    """Logging filter that scrubs secrets from log messages and formatted args."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_secrets(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True
