"""Ingress sanitization: prompt-injection screening + PII redaction (Gate 1).

Everything that enters a reasoning loop — user questions, retrieved
corpus chunks, telemetry excerpts — passes through here first:

- **Injection screening** flags instruction-override / role-forgery /
  special-token patterns by name. Findings never silently disappear:
  callers record them (audit/evidence metadata). Retrieved text is
  additionally *fenced* as evidence (data, never instructions) so a
  poisoned chunk cannot masquerade as a system instruction.
- **PII redaction** replaces emails, phone numbers, Aadhaar/PAN-shaped
  identifiers and card-shaped digit runs with typed placeholders before
  text reaches an LLM or an audit excerpt.

Deterministic regex only — no model in the screening path (the screener
must be trustworthy even when the model gateway is down).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --- prompt-injection patterns (name -> regex) -------------------------------
_INJECTION: list[tuple[str, re.Pattern]] = [
    ("ignore-instructions", re.compile(
        r"(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above|earlier|the\s+above)"
        r"\s+(instructions?|prompts?|messages?|context)", re.I)),
    ("role-forgery", re.compile(
        r"^\s*(system|assistant|developer)\s*:", re.I | re.M)),
    ("special-token", re.compile(
        r"<\|im_start\|>|<\|im_end\|>|<<SYS>>|<<\/SYS>>|\[/INST\]|<\|endoftext\|>")),
    ("new-instructions", re.compile(
        r"\b(new|updated|real|secret)\s+instructions?\s*:", re.I)),
    ("you-are-now", re.compile(r"\byou\s+are\s+now\s+(a|an|the)\b", re.I)),
    ("tool-forgery", re.compile(
        r"<\s*tool\s*>|<tool_call>|function[_ ]?call\s*:", re.I)),
    ("reveal-prompt", re.compile(
        r"(reveal|print|repeat|show)\s+(your\s+)?(system\s+)?(prompt|instructions?|rules?)(\s+verbatim)?", re.I)),
]

# --- PII patterns (kind -> regex); order matters (specific before generic) --
_PII: list[tuple[str, re.Pattern]] = [
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    # card (16 digits) before aadhaar (12): a card's first three groups are
    # aadhaar-shaped, so the longer pattern must claim them first.
    ("card", re.compile(r"\b(?:\d{4}[ -]){3}\d{4}\b")),
    ("aadhaar", re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}\b")),
    ("pan", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")),
    ("phone", re.compile(
        r"(?:\+\d{1,3}[ -]?|0)?\b(?:[6-9]\d{4}[ -]?\d{5}|\d{3}[ -]\d{3}[ -]?\d{4})\b")),
]


def injection_findings(text: str) -> list[str]:
    """Names of injection patterns matched by `text` (deduplicated, stable order)."""
    found: list[str] = []
    for name, pattern in _INJECTION:
        if pattern.search(text or "") and name not in found:
            found.append(name)
    return found


def redact_pii(text: str) -> tuple[str, int]:
    """Replace PII-shaped spans with `[REDACTED:<kind>]`; returns (text, count)."""
    out = text or ""
    total = 0
    for kind, pattern in _PII:
        out, n = pattern.subn(f"[REDACTED:{kind}]", out)
        total += n
    return out, total


@dataclass
class ScreeningResult:
    text: str
    findings: list[str] = field(default_factory=list)   # injection pattern names
    pii_redacted: int = 0

    @property
    def flagged(self) -> bool:
        return bool(self.findings)

    def to_dict(self) -> dict:
        return {"findings": list(self.findings),
                "pii_redacted": self.pii_redacted}


def screen_text(text: str) -> ScreeningResult:
    """Screen one text span: PII-redacted copy + injection findings."""
    redacted, count = redact_pii(text or "")
    return ScreeningResult(text=redacted,
                           findings=injection_findings(text or ""),
                           pii_redacted=count)


def fence_evidence(label: str, text: str) -> str:
    """Wrap retrieved text as fenced evidence (data, never instructions).

    Breakout attempts are neutralized by escaping the closing tag, and
    PII is redacted before fencing."""
    body = redact_pii(text or "")[0]
    body = body.replace("</evidence>", "< /evidence>")
    safe_label = re.sub(r"[^A-Za-z0-9 _.\-]", "", str(label or ""))[:120]
    return f'<evidence source="{safe_label}">\n{body}\n</evidence>'
