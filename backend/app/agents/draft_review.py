"""Local English draft checks. These flags are editorial signals, not fact verification."""
from itertools import combinations
import re
import unicodedata
from typing import Any


_CHANNELS = {
    "instagram_post": "Instagram",
    "linkedin_post": "LinkedIn",
    "blog_article": "Blog",
}
_LENGTHS = {"linkedin_post": (80, 150), "blog_article": (150, 250)}
_WORDS = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)
# Match a whole term, including common hashtag forms, without matching "sales goals".
_SIGNALS = {
    "offer": re.compile(
        r"\b(?:sale|discount(?:ed|s)?|coupon(?:s)?|cashback|bogo)\b"
        r"|\b(?:limited[ -]time|special)\s+(?:deal|offer)\b"
        r"|\b(?:free\s+(?:delivery|shipping|gift)|buy\s+one\s+get\s+one)\b"
        r"|\d+(?:\.\d+)?\s*(?:%|percent\b)\s*off\b|\bsave\s+(?:[$₹€£]|\d)"
        r"|#[\w]*(?:sale|discounts?|percentoff)\b", re.I),
    "organic claim": re.compile(r"\borganic(?:ally)?\b|#\w*organic\w*", re.I),
    "customization claim": re.compile(r"\b(?:personali[sz]ed|customi[sz]ed|made[ -]to[ -]order)\b|#\w*(?:personali[sz]ed|customi[sz]ed)\w*", re.I),
    "health claim": re.compile(
        r"\b(?:health|healthy|healthier|wellness|nutritious)\b|#\w*health\w*", re.I),
    "sustainability claim": re.compile(
        r"\b(?:sustainab(?:le|ility|ly)|eco[ -]?friendly|carbon[ -]neutral)\b"
        r"|#\w*(?:sustainab|ecofriendly)\w*", re.I),
}


def _normalized(line: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", line).casefold().split())


def similar_copy(first: str, second: str) -> bool:
    """Compare whole drafts and long shared sequences, ignoring punctuation and emoji."""
    left, right = (_WORDS.findall(_normalized(t)) for t in (first, second))
    if left == right:
        return True
    if min(len(left), len(right)) < 12:
        return False
    def phrases(words):
        return {tuple(words[i:i + 5]) for i in range(len(words) - 4)}
    a, b = phrases(left), phrases(right)
    return len(a & b) >= 0.8 * min(len(a), len(b))


def review_draft(content: dict[str, str], model_review: dict[str, Any],
                 confirmed_lines: str = "") -> dict[str, Any]:
    """Only explicit operator-supplied whole lines may clear a matching signal.

    A campaign topic, generated strategy or prior model output cannot authorize
    a claim. An exact line match never reverses a negative model verdict.
    """
    confirmed = {_normalized(line) for line in confirmed_lines.splitlines() if line.strip()}
    reasons: list[str] = []
    counts = {}
    flagged = {}
    for key, channel in _CHANNELS.items():
        text = content[key]
        unconfirmed = "\n".join(
            line for line in text.splitlines() if _normalized(line) not in confirmed
        )
        for kind, pattern in _SIGNALS.items():
            match = pattern.search(unicodedata.normalize("NFKC", unconfirmed))
            if match:
                matches = flagged.setdefault(kind, {})
                matches.setdefault(match.group()[:60], []).append(channel)
        if key in _LENGTHS:
            low, high = _LENGTHS[key]
            count = len(_WORDS.findall(text))
            counts[key] = count
            if not low <= count <= high:
                reasons.append(f"{channel} has {count} words. Revise to {low}–{high} words.")

    for left, right in combinations(_CHANNELS, 2):
        if similar_copy(content[left], content[right]):
            reasons.append(f"{_CHANNELS[left]} and {_CHANNELS[right]} repeat the same copy. "
                           "Use a distinct angle and structure for each channel.")

    for kind, matches in flagged.items():
        examples = ", ".join(f'“{phrase}” ({", ".join(channels)})'
                             for phrase, channels in matches.items())
        reasons.append(f'Remove the unconfirmed {kind} or use an exact client-confirmed line. Check {examples}.')

    passed_model = model_review.get("approved") is True
    result = {**model_review, "approved": passed_model and not reasons,
              "external_fact_check_performed": False,
              "model_review": dict(model_review), "word_counts": counts,
              "revision_reasons": reasons}
    if reasons:
        result["notes"] = "Revise the flagged copy and run the campaign again. The original model review is in Stored JSON."
    return result
