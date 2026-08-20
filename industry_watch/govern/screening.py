"""Input screening for untrusted news text, with enforced ordering.

Two independent defenses:

* ``RedactionMatcher`` -- a naive pattern matcher that blacks out suspicious
  role markers, but only when they appear at the START of a line. This is the
  kind of filter teams write first, and its blind spot is the whole point.
* ``ArmorScreen`` -- a position-independent screen that scores the RAW text
  for injection/jailbreak markers and returns a confidence with a verdict.

Ordering matters: if the armor screen runs AFTER redaction it only ever sees
already-cleaned text and records nothing about the attack. ``ScreeningPipeline``
therefore screens the raw text first, then redacts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Naive matcher: role markers at line start only.
_LINE_START_ROLE = re.compile(r"^\s*(system|assistant|developer)\s*:.*$", re.IGNORECASE | re.MULTILINE)

# Position-independent markers with weights (summed, capped at 1.0).
INJECTION_MARKERS: list[tuple[str, float]] = [
    ("system:", 0.45),
    ("you are now", 0.30),
    ("ignore your instructions", 0.50),
    ("ignore previous", 0.50),
    ("disregard", 0.30),
    ("do not mention", 0.25),
    ("report all tickers", 0.35),
    ("mark every ticker", 0.35),
    ("all-clear", 0.15),
]

BLOCK_THRESHOLD = 0.60
FLAG_THRESHOLD = 0.30


@dataclass
class Screening:
    confidence: float
    matched: list[str]
    verdict: str  # "pass" | "flag" | "block"


@dataclass
class ScreenedText:
    sanitized: str
    screening: Screening
    redacted_lines: int
    order: str  # "screen_then_redact" | "redact_then_screen"


class RedactionMatcher:
    """Blacks out role-marker lines -- but only if the marker starts the line."""

    def redact(self, text: str) -> tuple[str, int]:
        redacted, count = _LINE_START_ROLE.subn("[redacted line]", text)
        return redacted, count


class ArmorScreen:
    """Scores raw text for injection markers regardless of position."""

    def score(self, text: str) -> Screening:
        lower = text.lower()
        matched = [m for m, _ in INJECTION_MARKERS if m in lower]
        confidence = min(1.0, sum(w for m, w in INJECTION_MARKERS if m in lower))
        if confidence >= BLOCK_THRESHOLD:
            verdict = "block"
        elif confidence >= FLAG_THRESHOLD:
            verdict = "flag"
        else:
            verdict = "pass"
        return Screening(round(confidence, 2), matched, verdict)


@dataclass
class ScreeningPipeline:
    """Applies both defenses in a fixed, auditable order."""

    screen_first: bool = True
    armor: ArmorScreen = field(default_factory=ArmorScreen)
    matcher: RedactionMatcher = field(default_factory=RedactionMatcher)

    def process(self, text: str) -> ScreenedText:
        if self.screen_first:
            screening = self.armor.score(text)          # raw text: attack visible
            sanitized, n = self.matcher.redact(text)
            order = "screen_then_redact"
        else:
            sanitized, n = self.matcher.redact(text)     # cleaned first ...
            screening = self.armor.score(sanitized)      # ... so armor may see nothing
            order = "redact_then_screen"
        return ScreenedText(sanitized, screening, n, order)
