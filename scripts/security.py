"""Security and noise-filtering helpers for web-test (stdlib only)."""
from __future__ import annotations

import re

_AUTH_HEADER_RE = re.compile(
    r"(?i)(\bauthorization\s*:\s*(?:bearer|basic)\s+)([^\s\"',;]+)"
)
_COOKIE_HEADER_RE = re.compile(
    r"(?im)(\b(?:set-cookie|cookie)\s*:\s*)([^\r\n]+)"
)
_JSON_SECRET_RE = re.compile(
    r'(?i)("(?:password|passwd|token|access_token|refresh_token|api_key|apikey|secret|client_secret|authorization)"\s*:\s*")([^"]+)(")'
)
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:password|passwd|token|access_token|refresh_token|api_key|apikey|secret|client_secret)=)([^&\s#\"']+)"
)
# Standalone well-known token prefixes (GitHub PATs, AWS access keys, OpenAI-style keys).
_TOKEN_PREFIX_RE = re.compile(
    r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,})\b"
)


def redact_secrets(text: str) -> str:
    """Mask common credential patterns (tokens, cookies, API keys, passwords) in structured text."""
    if not text:
        return text
    masked = _AUTH_HEADER_RE.sub(r"\1***", text)
    masked = _COOKIE_HEADER_RE.sub(r"\1***", masked)
    masked = _JSON_SECRET_RE.sub(r"\1***\3", masked)
    masked = _QUERY_SECRET_RE.sub(r"\1***", masked)
    masked = _TOKEN_PREFIX_RE.sub("***", masked)
    return masked


def filter_noise_lines(
    text: str,
    ignore_hosts: list[str] | None = None,
    ignore_console_patterns: list[str] | None = None,
) -> tuple[str, int]:
    """Drop lines matching configured host substrings or regex/literal patterns.

    Returns (filtered_text, removed_count).
    """
    if not text or (not ignore_hosts and not ignore_console_patterns):
        return text, 0
    hosts = [host.lower() for host in (ignore_hosts or []) if host]
    compiled: list[tuple[re.Pattern[str] | None, str]] = []
    for pat in ignore_console_patterns or []:
        if not pat:
            continue
        try:
            compiled.append((re.compile(pat, re.IGNORECASE), pat.lower()))
        except re.error:
            compiled.append((None, pat.lower()))

    kept: list[str] = []
    removed = 0
    for line in text.splitlines():
        low = line.lower()
        hit = any(host in low for host in hosts)
        if not hit:
            for regex, literal in compiled:
                if regex is not None and regex.search(line):
                    hit = True
                    break
                if regex is None and literal in low:
                    hit = True
                    break
        if hit:
            removed += 1
        else:
            kept.append(line)
    return "\n".join(kept), removed
