"""Is Claude's explanation complete and easy to read? (Critic rules 9 and 10, LLM drafts only.)

    coverage(narrative, facts) -> [fix, ...]   rule 9: the three parts, the right content in each
    reading_grade(text) -> float               rule 10: Flesch-Kincaid grade level

Rule 9, what a first-time buyer needs from every report, checked in plain code:
- "Where you stand", "Why" and "What would help" are all there;
- "Why" names at least one of the risk factors the Risk model listed (risk_factor_N);
- "What would help" names the change ranked first (suggestion_1), when there is one.
Matching is by key words (or the amounts in the change's name), so Claude can phrase it freely.

Rule 10: the explanation reads at about an 8th-grade level. Flesch-Kincaid uses sentence length
and syllables per word; numbers and the part labels are left out, so "$450,000" or
"debt-to-income" in a short sentence don't count against it. A heuristic, so the limit
(READABILITY_MAX_GRADE, 10) leaves room above the target of 8.
"""
from __future__ import annotations

import re

from ..explainer.writer import REQUIRED_PARTS

_STOP = {"the", "and", "for", "with", "your", "from", "that", "this", "into", "over", "than", "more",
         "less", "size", "monthly", "compared", "ratio", "loan", "paying", "pay", "instead", "home",
         "price", "down", "a", "of", "on", "off", "in", "to", "an"}
_LABEL = re.compile(r"\*\*([^*]+):\*\*\s*")


def parts(narrative: list[str]) -> dict[str, str]:
    """'**Why:** text' paragraphs -> {"Why": "text"}."""
    out = {}
    for p in narrative:
        m = _LABEL.match(p.strip())
        if m:
            out[m.group(1).strip()] = p.strip()[m.end():]
    return out


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z][a-z\-]+", text.lower()))


def _keywords(name: str) -> set[str]:
    words = {w for w in _words(name) if len(w) >= 3 and w not in _STOP}
    return words | {w.split("-")[0] for w in words if "-" in w}


def _amounts(text: str) -> set[str]:
    return set(re.findall(r"\$[\d,]+|\d+(?:\.\d+)?%", text))


def _numbered(facts: dict, prefix: str) -> list[str]:
    keys = sorted((k for k in facts if k.startswith(prefix) and k[len(prefix):].isdigit()),
                  key=lambda k: int(k[len(prefix):]))
    return [facts[k] for k in keys]


def coverage(narrative: list[str], facts: dict) -> list[str]:
    got = parts(narrative)
    fixes = [f"Add the '{name}' part (one to three short sentences)." for name in REQUIRED_PARTS
             if not got.get(name, "").strip()]
    why = got.get("Why", "")
    factors = [f.split(":", 1)[0] for f in _numbered(facts, "risk_factor_")]
    if why and factors and not any(_keywords(name) & _words(why) for name in factors):
        fixes.append(f"In 'Why', name the biggest risk factor the model found ({factors[0]}) and why it matters.")
    helps = got.get("What would help", "")
    top = facts.get("suggestion_1")
    if helps and top:
        label = top.split(":", 1)[0]
        named = (_amounts(label) & _amounts(helps)) or (_keywords(label) & _words(helps))
        if not named:
            fixes.append(f"In 'What would help', point to the change ranked first: \"{label}\".")
    return fixes


def _syllables(word: str) -> int:
    w = word.lower().strip("-")
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups) - (1 if w.endswith("e") and not w.endswith(("le", "ee")) and len(groups) > 1 else 0)
    return max(1, n)


def reading_grade(text: str) -> float:
    """Flesch-Kincaid grade level of plain text (part labels and numbers left out)."""
    text = _LABEL.sub("", text)
    sentences = [s for s in re.split(r"[.!?]+(?:\s|$)", text) if re.search(r"[A-Za-z]", s)]
    words = re.findall(r"[A-Za-z][A-Za-z'\-]*", text)
    if not sentences or not words:
        return 0.0
    syllables = sum(sum(_syllables(part) for part in w.split("-")) for w in words)
    return round(0.39 * len(words) / len(sentences) + 11.8 * syllables / len(words) - 15.59, 1)
