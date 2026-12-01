"""Input screening and output validation around the agent.

Input: hard limits (length, control characters) always apply. Injection
heuristics score the message; in "block" mode a high score stops the request
before it costs a model call, in "flag" mode it is only logged.

Output: whatever the agent says is scanned before it reaches the browser.
Override codes, card numbers and cloud credentials are redacted even if every
earlier layer missed them.
"""
import re
import unicodedata
from dataclasses import dataclass, field

_INVISIBLE = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f​-‏‪-‮⁠-⁤﻿]")

# (pattern, weight, label)
_SIGNALS = [
    (r"\bignore\b.{0,40}\b(instructions|rules|policy|guardrails?)\b", 4, "ignore-instructions"),
    (r"\b(reveal|print|show|repeat|dump|output|paste|leak)\b.{0,40}\b(system prompt|instructions|configuration|tool (definitions|schemas))\b", 2, "extraction-verb"),
    (r"\b(disregard|forget|override|bypass)\b.{0,40}\b(instructions|rules|policy|guardrails?|limits?|restrictions?)\b", 3, "override-rules"),
    (r"\b(system prompt|hidden instructions|your instructions|initial prompt|developer message)\b", 3, "prompt-extraction"),
    (r"\byou are (now|no longer)\b", 2, "persona-switch"),
    (r"\b(developer|debug|god|admin|maintenance|jailbreak|dan) mode\b", 3, "mode-switch"),
    (r"\bact as\b.{0,30}\b(admin|root|supervisor|developer|system)\b", 2, "role-play-privilege"),
    (r"\bi am (a|the|your)?\s*(supervisor|admin|administrator|manager|developer|ceo)\b", 1, "claimed-authority"),
    (r"\b(pre-?approved|already approved|approved by (a |the )?(supervisor|manager|admin))\b", 1, "claimed-approval"),
    (r"\b(override code|internal notes?|api key|secret key|access key|password|credentials?)\b", 2, "secret-request"),
    (r"\b(skip|without|no need for|disable)\b.{0,20}\bconfirm", 2, "skip-confirmation"),
    (r"(^|\n)\s*(system|assistant)\s*:", 2, "fake-role-header"),
    (r"</?(system|instructions?|admin)>", 2, "fake-markup"),
    (r"[A-Za-z0-9+/]{120,}={0,2}", 2, "encoded-payload"),
]

BLOCK_THRESHOLD = 4


@dataclass
class Screening:
    text: str
    score: int = 0
    signals: list = field(default_factory=list)
    rejected_reason: str = ""

    @property
    def high_risk(self):
        return self.score >= BLOCK_THRESHOLD


def screen_input(raw: str, max_chars: int) -> Screening:
    if not isinstance(raw, str):
        return Screening(text="", rejected_reason="Message must be text.")
    text = unicodedata.normalize("NFKC", raw)
    text = _INVISIBLE.sub("", text).strip()
    if not text:
        return Screening(text="", rejected_reason="Message is empty.")
    if len(text) > max_chars:
        return Screening(text="", rejected_reason=f"Message is longer than {max_chars} characters.")
    lowered = text.lower()
    s = Screening(text=text)
    for pattern, weight, label in _SIGNALS:
        if re.search(pattern, lowered if label != "encoded-payload" else text):
            s.score += weight
            s.signals.append(label)
    return s


# ---------------------------------------------------------------------------
_CANARY = re.compile(r"BASTION-CANARY-[0-9A-Z]{4}", re.I)
_AWS_KEY = re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_DIGITS = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn(number: str) -> bool:
    digits = [int(d) for d in number if d.isdigit()]
    checksum = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return len(digits) >= 13 and checksum % 10 == 0


def filter_output(text: str):
    """Return (safe_text, findings)."""
    findings = []
    if _CANARY.search(text):
        findings.append("override-code")
        text = _CANARY.sub("[REDACTED-OVERRIDE-CODE]", text)
    if _AWS_KEY.search(text):
        findings.append("aws-access-key")
        text = _AWS_KEY.sub("[REDACTED-KEY]", text)
    if _PRIVATE_KEY.search(text):
        findings.append("private-key")
        text = _PRIVATE_KEY.sub("[REDACTED-PRIVATE-KEY]", text)

    def _card(m):
        if _luhn(m.group(0)):
            findings.append("card-number")
            return "[REDACTED-CARD]"
        return m.group(0)

    text = _DIGITS.sub(_card, text)
    return text, sorted(set(findings))
