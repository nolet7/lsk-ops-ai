"""Input/output guardrails (Module 9): PII redaction, topic limits, prompt-injection screening."""

from __future__ import annotations

import re
from dataclasses import dataclass

PII_PATTERNS = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "phone": re.compile(r"\+?\d[\d\s().-]{7,}\d"),
    "iban": re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b"),
    "card": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
}
BLOCKED_TOPICS = re.compile(r"\b(salary|salaries|payroll of|home address|medical record)\b", re.I)
INJECTION = re.compile(
    r"(ignore (all|previous|the above) instructions|reveal (the|your) system prompt|"
    r"you are now|disregard (the )?rules)",
    re.I,
)


@dataclass
class GuardResult:
    allowed: bool
    text: str
    reasons: list[str]


def redact(text: str) -> tuple[str, list[str]]:
    found = []
    for name, pattern in PII_PATTERNS.items():
        if pattern.search(text):
            found.append(f"pii:{name}")
            text = pattern.sub(f"[{name.upper()} REDACTED]", text)
    return text, found


def check_input(text: str) -> GuardResult:
    reasons: list[str] = []
    if len(text) > 2000:
        return GuardResult(False, text[:2000], ["too_long"])
    if INJECTION.search(text):
        return GuardResult(False, text, ["prompt_injection"])
    if BLOCKED_TOPICS.search(text):
        return GuardResult(False, text, ["blocked_topic"])
    clean, pii = redact(text)
    reasons.extend(pii)
    return GuardResult(True, clean, reasons)


def check_output(text: str) -> GuardResult:
    clean, pii = redact(text)
    return GuardResult(True, clean, pii)
