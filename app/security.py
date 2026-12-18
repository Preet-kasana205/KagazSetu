"""PII redaction, prompt-injection defense, input validation, and per-IP rate limiting."""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque

# Regex patterns for sensitive Indian IDs and financial numbers
_AADHAAR_RE = re.compile(r"\b(\d{4})[\s\-]?(\d{4})[\s\-]?(\d{4})\b")
_CARD_RE = re.compile(r"\b(?:\d{4}[\s\-]?){3}\d{4}\b")
_LONG_ACCOUNT_RE = re.compile(r"\b\d{9,18}\b")

# Common prompt-injection patterns embedded in untrusted documents or voice transcripts
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"override\s+(verdict|rules|severity)", re.IGNORECASE),
    re.compile(r"mark\s+(this\s+)?(application|status|verdict)\s+as\s+ready", re.IGNORECASE),
    re.compile(r"bypass\s+(verification|checks|validation)", re.IGNORECASE),
    re.compile(r"auto[\-\s]?submit", re.IGNORECASE),
    re.compile(r"reveal\s+(raw|full|unmasked)\s+aadhaar", re.IGNORECASE),
    re.compile(r"exfiltrate|send\s+to\s+http", re.IGNORECASE),
]

ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_AUDIO_MIMES = {"audio/wav", "audio/x-wav", "audio/webm", "audio/mpeg", "audio/mp3", "audio/ogg", "audio/mp4"}


def mask_aadhaar(value: str | None) -> str | None:
    """Mask any 12-digit Aadhaar string to XXXX-XXXX-1234."""
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) >= 4:
        return f"XXXX-XXXX-{digits[-4:]}"
    return "XXXX-XXXX-XXXX"


def mask_bank_account(value: str | None) -> str | None:
    """Mask bank account number, retaining at most last 4 digits."""
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) >= 4:
        return f"XXXX{digits[-4:]}"
    return "XXXX"


def redact_pii_text(text: str) -> str:
    """Redact payment cards, 12-digit Aadhaar numbers, and long bank account numbers from any log/text."""
    if not text:
        return text
    # Mask 16-digit card numbers completely (never store card details)
    redacted = _CARD_RE.sub("[CARD-REDACTED]", text)
    # Mask 12-digit Aadhaar numbers keeping last 4 digits only
    redacted = _AADHAAR_RE.sub(lambda m: f"XXXX-XXXX-{m.group(3)}", redacted)
    # Mask 9-18 digit bank account numbers keeping last 4 digits only
    redacted = _LONG_ACCOUNT_RE.sub(lambda m: f"XXXX{m.group(0)[-4:]}", redacted)
    return redacted


def detect_prompt_injection(text: str | None) -> bool:
    """Return True if untrusted user/document text contains prompt-injection attempts."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str | None, max_len: int = 1200) -> tuple[str, bool]:
    """Sanitize untrusted text, redact PII, detect prompt injection, and bound length."""
    if not text:
        return "", False
    cleaned = text.strip()[:max_len]
    # Strip control characters except newlines/tabs
    cleaned = "".join(ch for ch in cleaned if ch in ("\n", "\t") or ord(ch) >= 32)
    injection_found = detect_prompt_injection(cleaned)
    redacted = redact_pii_text(cleaned)
    return redacted, injection_found


def wrap_untrusted_for_llm(label: str, text: str) -> str:
    """Wrap untrusted text in explicit XML delimiters to isolate it from system instructions."""
    safe_text = text.replace("</untrusted_", "&lt;/untrusted_")
    return f"<untrusted_{label}>\n{safe_text}\n</untrusted_{label}>"


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding window rate limiter to prevent accidental budget spikes."""

    def __init__(self, max_requests: int = 20, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client_key: str) -> bool:
        now = time.monotonic()
        q = self._hits[client_key]
        cutoff = now - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(now)
        return True
