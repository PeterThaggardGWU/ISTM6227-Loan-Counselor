"""PDF guide -> topics -> chunks.

Fannie Mae's guides bookmark every topic as "<ID>, <Title> (<MM/DD/YYYY>)", e.g.
"B3-6-02, Debt-to-Income Ratios (04/02/2025)" or "B-8.1-04, Termination of Conventional Mortgage
Insurance (05/15/2019)". The bookmarks give each topic's ID, title, date and first page; the text
runs from the topic's heading to the next topic's heading. The "Recent Related Announcements"
table that closes each topic is dropped (it lists bulletins, not rules).

Only build_index.py imports this module (it needs pypdfium2); the service never does.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .store import Chunk
from .text import normalize

TOPIC = re.compile(r"^([A-F]\d*-[\d.]+-\d{2}),\s*(.+?)\s*\((\d\d)/(\d\d)/(\d{4})\)$")
HEADER = re.compile(r"^Published [A-Z][a-z]+ \d{1,2}, \d{4}$")
FOOTNOTE_MARK = re.compile(r"^\d{1,2}$")
CLOSING_TABLE = re.compile(r"(?m)^Recent Related Announcements$")

CHUNK_TARGET = 1200      # characters per chunk (about 270 tokens: within bge-small's 512-token window)
CHUNK_MAX = 1600
OVERLAP_MAX = 300        # carry the last line into the next chunk when it is at most this long


@dataclass
class Topic:
    section_id: str
    title: str
    date: str                      # ISO, the topic's own effective/revision date
    page: int                      # 1-based PDF page of the heading
    lines: list[tuple[int, str]]   # (1-based page, line) after clean-up


def _page_lines(page_text: str) -> list[str]:
    lines = [l.strip() for l in normalize(page_text).split("\n")]
    if lines and HEADER.match(lines[0]):
        lines = lines[1:]
        if lines and lines[0].isdigit():          # printed page number under the header
            lines = lines[1:]
    return [l for l in lines if l and not FOOTNOTE_MARK.match(l)]


def read_guide_pdf(path: Path) -> tuple[list[Topic], int]:
    """Topics of one Fannie Mae guide PDF, and its page count."""
    import pypdfium2 as pdfium   # build-time dependency only

    doc = pdfium.PdfDocument(str(path))
    try:
        pages = [_page_lines(doc[i].get_textpage().get_text_bounded()) for i in range(len(doc))]
        marks = []
        for bm in doc.get_toc():
            m = TOPIC.match(normalize(bm.get_title()).strip())
            dest = bm.get_dest()
            if m and dest is not None:
                marks.append((m, dest.get_index()))
        page_count = len(doc)
    finally:
        doc.close()

    # One stream of (page, line) so a topic can start mid-page and run across pages.
    stream = [(p + 1, line) for p, lines in enumerate(pages) for line in lines]
    first_line_of_page = {}
    for i, (p, _) in enumerate(stream):
        first_line_of_page.setdefault(p, i)

    starts = []
    for m, page_index in marks:
        sid = m.group(1)
        i = first_line_of_page.get(page_index + 1, len(stream))
        j = next((k for k in range(i, min(i + 400, len(stream))) if stream[k][1].startswith(f"{sid},")), i)
        starts.append((j, m))
    starts.sort(key=lambda s: s[0])

    topics = []
    for n, (j, m) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(stream)
        body = stream[j:end]
        # drop the heading itself (it can wrap over two or three lines, ending with the date)
        for k in range(min(4, len(body))):
            if re.search(r"\(\d\d/\d\d/\d{4}\)$", body[k][1]):
                body = body[k + 1:]
                break
        # drop the closing announcements table and anything after it
        cut = next((k for k, (_, line) in enumerate(body) if CLOSING_TABLE.match(line)), len(body))
        sid, title, mm, dd, yyyy = m.groups()
        topics.append(Topic(section_id=sid, title=title, date=f"{yyyy}-{mm}-{dd}",
                            page=stream[j][0] if j < len(stream) else 1, lines=body[:cut]))
    return topics, page_count


WRAPPED_LINE = 60        # a physical line at least this long ran to the margin, so the text continues


def _flow(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Join wrapped PDF lines into paragraphs and bullets, keeping the page each one starts on.

    A line joins the one before only if that one doesn't end a sentence and either ran to the
    margin (it was wrapped) or this line continues in lowercase. Short headings ("General
    Requirements") stay lines of their own. So does any line that appears twice in the topic
    without ending a sentence: each topic lists its subheadings in its introduction, then uses
    them as headings, so a repeated line is a heading however long it is.
    """
    counts = Counter(line for _, line in lines)
    heading = {line for line, n in counts.items() if n > 1 and not line.endswith((".", ":", ";", "?"))}
    out: list[tuple[int, str]] = []
    prev_len, prev_heading = 0, False
    for page, line in lines:
        joins = (out and not line.startswith(("•", "⚬")) and line not in heading and not prev_heading
                 and not out[-1][1].endswith((".", ":", ";", "?"))
                 and (prev_len >= WRAPPED_LINE or line[:1].islower()))
        if joins:
            out[-1] = (out[-1][0], f"{out[-1][1]} {line}")
        else:
            out.append((page, line))
        prev_len, prev_heading = len(line), line in heading
    return out


def _split_long(page: int, para: str) -> list[tuple[int, str]]:
    if len(para) <= CHUNK_MAX:
        return [(page, para)]
    parts, cur = [], ""
    for sentence in re.split(r"(?<=[.;:])\s+", para):
        if cur and len(cur) + len(sentence) + 1 > CHUNK_TARGET:
            parts.append((page, cur))
            cur = ""
        cur = f"{cur} {sentence}".strip()
        while len(cur) > CHUNK_MAX:                # a single run-on "sentence" (tables do this)
            cut = cur.rfind(" ", 0, CHUNK_TARGET)
            cut = cut if cut > 0 else CHUNK_TARGET
            parts.append((page, cur[:cut]))
            cur = cur[cut:].strip()
    if cur:
        parts.append((page, cur))
    return parts


def _drop_introduction(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Drop the boilerplate opening: ["Introduction"] / "This topic contains information on X,
    including:" (Selling Guide) or "This topic contains the following:" (Servicing Guide) / the
    list of the topic's subheadings (lines that appear again later)."""
    if not lines:
        return lines
    start = 1 if lines[0][1] == "Introduction" else 0
    if start == 0 and not lines[0][1].startswith("This topic contains"):
        return lines
    k = start
    while k < len(lines) and k < start + 5 and not lines[k][1].endswith((":", ".")):
        k += 1                                   # the "This topic contains ..." sentence, maybe wrapped
    if k >= len(lines) or not lines[k][1].endswith(("including:", "the following:")):
        return lines[start:]                     # an introduction with real content: keep it
    rest = [line for _, line in lines[k + 1:]]
    n = 0
    while k + 1 + n < len(lines) and rest[n] in rest[n + 1:]:
        n += 1                                   # subheadings listed here reappear in the body
    return lines[k + 1 + n:]


def chunk_topic(topic: Topic, source_id: str, source_name: str) -> list[Chunk]:
    paras = [piece for page, para in _flow(_drop_introduction(topic.lines)) for piece in _split_long(page, para)]
    chunks: list[Chunk] = []
    cur: list[tuple[int, str]] = []

    def emit():
        n = len(chunks)
        chunks.append(Chunk(id=f"{source_id}:{topic.section_id}#{n}", source_id=source_id, source=source_name,
                            section_id=topic.section_id, title=topic.title, date=topic.date,
                            page=cur[0][0], text="\n".join(p for _, p in cur)))

    size, fresh = 0, 0          # fresh: paragraphs in cur that aren't the carried-over overlap
    for page, para in paras:
        if cur and size + len(para) > CHUNK_TARGET:
            emit()
            last = cur[-1]
            cur = [last] if len(last[1]) <= OVERLAP_MAX else []
            size, fresh = sum(len(p) for _, p in cur), 0
        cur.append((page, para))
        size += len(para) + 1
        fresh += 1
    if fresh:
        emit()
    return chunks
