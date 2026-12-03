"""Text helpers shared by the build and the query side: normalizing, tokenizing, excerpts."""
from __future__ import annotations

import re
import unicodedata

# Words too common in the guides to help ranking.
STOPWORDS = frozenset("""
a an and are as at be been being but by can could do does for from had has have how i if in into is it
its may me might must my no not of on or our shall should so such than that the their them then there
these they this those to under upon was we were what when where which while who whom why will with would
you your yours
""".split())

_TOKEN = re.compile(r"[a-z0-9]+")
_SENTENCE_END = re.compile(r"(?<=[.;:!?])\s+(?=[A-Z0-9•(])")


# Words borrowers use that the guides don't (acronyms and everyday terms), with the guides' wording.
# expand_query() appends the guide terms; the original words stay, so nothing is lost.
GLOSSARY = {
    "pmi": "mortgage insurance",
    "mi": "mortgage insurance",
    "dti": "debt-to-income ratio",
    "ltv": "loan-to-value ratio",
    "cltv": "combined loan-to-value ratio",
    "hoa": "homeowners association project",
    "condominium": "condo",
    "fico": "credit score",
    "down payment assistance": "community seconds grants",
    "closing costs": "closing costs interested party contributions",
    "in the bank": "reserves assets",
    "savings left": "reserves",
    "can't pay": "hardship delinquency workout forbearance",
    "lose my job": "hardship unemployment forbearance",
    "get rid of": "termination cancel",
    "go away": "termination cancel",
    "cancel": "termination",
}
_GLOSSARY = [(re.compile(rf"\b{re.escape(k)}\b", re.I), v) for k, v in GLOSSARY.items()]


def expand_query(query: str) -> str:
    extra = [v for pat, v in _GLOSSARY if pat.search(query)]
    return f"{query} {' '.join(extra)}" if extra else query


def normalize(text: str) -> str:
    """NFKC (splits ligatures such as 'ﬁ'), unify line breaks and quotes."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


def stem(word: str) -> str:
    """A deliberately small, deterministic suffix stripper (plurals and a few endings)."""
    if len(word) <= 3 or word.isdigit():
        return word
    for suffix, repl in (("ies", "y"), ("sses", "ss"), ("ness", ""), ("ing", ""), ("ed", ""), ("s", "")):
        if word.endswith(suffix) and not (suffix == "s" and word.endswith(("ss", "us", "is"))):
            out = word[: -len(suffix)] + repl
            if len(out) >= 3:
                return out
    return word


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens, stopwords dropped, lightly stemmed. 'debt-to-income' -> debt, income."""
    return [stem(t) for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


def flow(text: str) -> str:
    """PDF lines -> running text: join wrapped lines, keep bullets on their own line."""
    out: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if out and not line.startswith(("•", "⚬", "-")) and not out[-1].endswith((".", ":", ";")):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return "\n".join(out)


def _is_heading(unit: str) -> bool:
    return len(unit) < 120 and not unit.endswith((".", ":", ";", "?", "!")) and not unit.startswith(("•", "⚬"))


def _units(text: str) -> list[str]:
    return [s.strip() for para in text.split("\n") for s in _SENTENCE_END.split(para.strip()) if s.strip()]


def _cut(out: str, limit: int) -> str:
    return out if len(out) <= limit else out[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def windows(text: str, limit: int = 600) -> list[str]:
    """Every candidate excerpt of a chunk: from each sentence that isn't a heading, as many whole
    sentences as fit in `limit`, without a heading at the end. Verbatim, in document order."""
    units = _units(text)
    out: list[str] = []
    for i, u in enumerate(units):
        if _is_heading(u):
            continue
        j, length = i + 1, len(u)
        while j < len(units) and length + 1 + len(units[j]) <= limit:
            length += 1 + len(units[j])
            j += 1
        while j > i + 1 and _is_heading(units[j - 1]):
            j -= 1
        w = _cut(" ".join(units[i:j]), limit)
        if w not in out:
            out.append(w)
    return out


def span(text: str, start: str, end: str | None = None, limit: int = 600) -> str | None:
    """Verbatim text from the sentence containing `start` through the one containing `end`
    (just the start sentence when end is None), cut to `limit`. None if a phrase isn't there."""
    units = _units(text)
    i = next((k for k, u in enumerate(units) if start in u), None)
    if i is None:
        return None
    j = i if end is None else next((k for k in range(i, len(units)) if end in units[k]), None)
    if j is None:
        return None
    return _cut(" ".join(units[i:j + 1]), limit)


def excerpt(text: str, query_terms: set[str], limit: int = 600) -> str:
    """The run of consecutive sentences (at most `limit` characters) that holds the most query terms.

    Units are the chunk's paragraphs, split into sentences. Headings (short lines that don't end
    a sentence) score nothing, and a run never starts or ends on one. Deterministic: ties go to
    the earliest run. The result is verbatim chunk text (a sentence longer than the limit is cut
    at a word and ends with '…'), so a citation can be checked against the source.
    """
    units = _units(text)
    if not units:
        return ""
    heading = [_is_heading(u) for u in units]
    hits = [0 if h else len(set(tokenize(u)) & query_terms) for u, h in zip(units, heading)]
    starts = [i for i, h in enumerate(heading) if not h] or [0]
    best, best_score = (starts[0], starts[0] + 1), -1
    for i in starts:
        length, score = 0, 0
        for j in range(i, len(units)):
            length += len(units[j]) + (1 if j > i else 0)
            if length > limit and j > i:
                break
            score += hits[j]
            if score > best_score and not heading[j]:
                best, best_score = (i, j + 1), score
    return _cut(" ".join(units[best[0]:best[1]]), limit)
