"""Output-side secret redaction — sanitises tool output before it enters
WorkingMemory so that API keys, tokens, and connection strings never leak
into the belief graph or audit logs.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Patterns — compiled once at module load
# ---------------------------------------------------------------------------

# API key prefixes (OpenAI, GitHub, AWS)
_API_KEY_RE = re.compile(
    r"(?P<prefix>sk-[a-zA-Z0-9_-]{20,}|ghp_[a-zA-Z0-9]{30,}|AKIA[A-Z0-9]{16})",
)

# Generic "looks like a secret" — long hex or base64 blobs
_LONG_BLOB_RE = re.compile(
    r"(?P<blob>[A-Za-z0-9+/=_-]{40,})",
)

# Database / cache URLs
_DB_URL_RE = re.compile(
    r"(?P<url>"
    r"(?:DATABASE_URL|REDIS_URL|MONGO(?:DB)?_URL|MYSQL_URL|POSTGRES_URL)"
    r"\s*[:=]\s*[\"\']?"
    r"[^\s\"\'<>]+"
    r")",
    re.IGNORECASE,
)

# .env file references
_ENV_REF_RE = re.compile(
    r"(?P<ref>"
    r"\.env(?:\.\w+)?(?:\b|/)"
    r"|load_dotenv\([^)]*\)"
    r"|dotenv\s*\.\s*(?:get|load|values)"
    r")",
    re.IGNORECASE,
)

# Generic secret env-var assignments (KEY=secret_value with common names)
_SECRET_VAR_RE = re.compile(
    r"(?P<var>"
    r"(?:SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|ACCESS_KEY|AUTH)"
    r"[A-Z0-9_]*"
    r"\s*[:=]\s*[\"\']?"
    r"[^\s\"\'<>]{8,}"
    r")",
    re.IGNORECASE,
)

_REDACCTED = "[REDACTED]"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def redact_secrets(text: str) -> str:
    """Return *text* with detected secrets replaced by ``[REDACTED]``.

    Applies patterns in priority order so that specific matches (API keys,
    DB URLs) are redacted before the generic blob heuristic.
    """
    # 1. Specific patterns first
    text = _API_KEY_RE.sub(_redact_group("prefix"), text)
    text = _DB_URL_RE.sub(_redact_group("url"), text)
    text = _SECRET_VAR_RE.sub(_redact_group("var"), text)
    text = _ENV_REF_RE.sub(_redact_group("ref"), text)

    # 2. Generic long-blob heuristic — only redact if it looks like
    #    base64 (contains + or / or =) OR is all hex and >= 40 chars.
    def _blob_replace(m: re.Match) -> str:
        blob = m.group("blob")
        # Skip if it looks like ordinary prose (spaces, common words)
        if any(c in blob for c in "+/="):
            return _REDACCTED
        if re.fullmatch(r"[0-9a-fA-F]{40,}", blob):
            return _REDACCTED
        return blob  # leave alphanumeric-only blobs alone

    text = _LONG_BLOB_RE.sub(_blob_replace, text)
    return text


def _redact_group(group_name: str):
    """Return a replacement function that replaces the named group."""
    def _repl(m: re.Match) -> str:
        return _REDACCTED
    return _repl
