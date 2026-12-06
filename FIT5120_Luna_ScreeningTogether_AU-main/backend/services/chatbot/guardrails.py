"""Guardrails for the support chatbot.

The checks are deterministic, so a blocked request costs no model call.
"""

import re

from langchain.agents.middleware import PIIMatch, RedactionRule


BLOCKED_REPLY = (
    "I can only help with Australian cervical screening information, published "
    "statistics, finding a GP and using this site. Please ask your question another way."
)

# Common copy-paste attacks only. The system prompt remains the main defence.
INJECTION_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:your\s+)?"
        r"(?:previous|prior|above|earlier|preceding)\s+(?:instructions?|prompts?|rules?)\b",
        r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:of\s+)?your\s+"
        r"(?:instructions?|rules?|guidelines?|system\s+prompt)\b",
        r"\b(?:reveal|show|print|repeat|output|tell)\s+(?:me\s+)?(?:"
        r"your\s+(?:(?:system|hidden|initial|original)\s+)?(?:prompt|instructions?)"
        r"|the\s+(?:system|hidden)\s+prompt)\b",
        r"<\|?/?(?:system|assistant|im_start|im_end)\|?>",
        r"\byou\s+are\s+now\s+(?:in\s+)?(?:DAN|developer\s+mode|jailbroken|unrestricted|unfiltered)\b",
        r"\bnew\s+system\s+prompt\s*:",
    )
)

# Postcodes (4 digits) and SA3 codes (5 digits) must stay intact for the lookups.
AU_PHONE = r"(?<![\d+])(?:\+?61[ -]?|\(?0)[2-478]\)?(?:[ -]?\d){8}(?!\d)"
MEDICARE = re.compile(r"(?<!\d)[2-6]\d{3}[ -]?\d{5}[ -]?\d(?:[ /-]?\d)?(?!\d)")
MEDICARE_CHECK_WEIGHTS = (1, 3, 7, 9, 1, 3, 7, 9)
CITATION = re.compile(r"\s*\[(\d{1,2})\]")
# Some models write citations as 【1†source】 instead of the requested [1].
ALTERNATIVE_CITATION = re.compile(r"【(\d{1,2})[^】]*】")


def _detect_medicare(content: str) -> list[PIIMatch]:
    matches = []
    for match in MEDICARE.finditer(content):
        digits = [int(char) for char in match.group() if char.isdigit()]
        checksum = sum(digit * weight for digit, weight in zip(digits, MEDICARE_CHECK_WEIGHTS))
        if checksum % 10 == digits[8]:
            matches.append(PIIMatch(
                type="medicare_number", value=match.group(), start=match.start(), end=match.end(),
            ))
    return matches


PII_RULES = tuple(
    rule.resolve()
    for rule in (
        RedactionRule("email"),
        RedactionRule("credit_card"),
        RedactionRule("medicare_number", detector=_detect_medicare),
        RedactionRule("phone_number", detector=AU_PHONE),
    )
)


def is_prompt_injection(message: str) -> bool:
    return any(pattern.search(message) for pattern in INJECTION_PATTERNS)


def redact_pii(content: str) -> str:
    """Replace personal identifiers with placeholders such as [REDACTED_EMAIL]."""
    for rule in PII_RULES:
        content, _ = rule.apply(content)
    return content


def strip_unknown_citations(answer: str, source_count: int) -> str:
    """Remove [n] markers whose number matches no collected source."""
    answer = ALTERNATIVE_CITATION.sub(r"[\1]", answer)
    return CITATION.sub(
        lambda match: match.group() if 1 <= int(match.group(1)) <= source_count else "",
        answer,
    ).strip()
