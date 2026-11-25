"""Isolated model views; retained source and display content are never edited."""

import re
from dataclasses import dataclass, replace

URL = re.compile(r"(?i)\b(?:https?://|ftp://|mailto:|www\.)[^\s<>\"\[\]]+")
MARKDOWN = re.compile(r"!?\[([^\]\n]{1,1024})\]\(")
REFERENCE = re.compile(r"(?m)^\s{0,3}\[[^\]\n]+\]:\s*\S+[^\n]*")
REF_LINK = re.compile(r"!?\[([^\]\n]+)\]\[[^\]\n]*\]")
HTML_TAG = re.compile(r"</?(?:a|img)\b(?:\s+[^>]*|/?)>", re.IGNORECASE)


@dataclass(frozen=True)
class View:
    text: str
    offsets: tuple[int, ...]
    source_chars: int
    complete: bool
    removed_urls: int = 0
    incidental_ranges: tuple[tuple[int, int], ...] = ()


def bounded_view(text: str, budget: int = 16000) -> View:
    """Freeze balanced source excerpts before URL intervention; exact offsets remain."""
    if budget < 300:
        raise ValueError("budget_too_small")
    if len(text.encode()) <= budget:
        return View(text, tuple(range(len(text))), len(text), True)
    parts = []
    each = (budget - 90) // 3
    for center, mode in [(0, "head"), (len(text) // 2, "middle"), (len(text), "tail")]:
        if mode == "head":
            start, end = 0, min(len(text), each)
        elif mode == "tail":
            start, end = max(0, len(text) - each), len(text)
        else:
            start, end = max(0, center - each // 2), min(len(text), center + each // 2)
        while len(text[start:end].encode()) > each:
            if mode == "tail":
                start += max(1, (end - start) // 12)
            else:
                end -= max(1, (end - start) // 12)
        parts.append((start, end))
    # Mark omission explicitly; never present disjoint pieces as contiguous evidence.
    output, offsets = [], []
    for index, (start, end) in enumerate(parts):
        if index:
            marker = "\n\n[... source excerpt omitted ...]\n\n"
            output.append(marker)
            offsets.extend([-1] * len(marker))
        output.append(text[start:end])
        offsets.extend(range(start, end))
    result = "".join(output)
    assert len(result.encode()) <= budget
    return View(result, tuple(offsets), len(text), False)


def without_urls(view: View, original_text: str | None = None) -> View:
    """Drop URL destinations/markup, preserve readable labels and source positions."""
    if original_text is not None and not view.complete:
        # Detect full URLs before sampling, including targets cut by an excerpt edge.
        full = without_urls(
            View(original_text, tuple(range(len(original_text))), len(original_text), True)
        )
        allowed = set(full.offsets)
        keep = [i for i, offset in enumerate(view.offsets) if offset < 0 or offset in allowed]
        return View(
            "".join(view.text[i] for i in keep),
            tuple(view.offsets[i] for i in keep),
            view.source_chars,
            view.complete,
            full.removed_urls,
        )
    text = view.text
    remove = set()
    count = 0
    for match in MARKDOWN.finditer(text):
        pos, depth = match.end(), 1
        while pos < len(text) and depth:
            if text[pos] == "(" and (pos == 0 or text[pos - 1] != "\\"):
                depth += 1
            elif text[pos] == ")" and (pos == 0 or text[pos - 1] != "\\"):
                depth -= 1
            pos += 1
        if depth:
            continue  # Malformed links remain available to the bare-URL pass.
        remove.update(range(match.start(), match.start(1)))
        remove.update(range(match.end(1), pos))
        count += 1
    for match in REF_LINK.finditer(text):
        remove.update(range(match.start(), match.start(1)))
        remove.update(range(match.end(1), match.end()))
    for match in REFERENCE.finditer(text):
        remove.update(range(match.start(), match.end()))
        count += 1
    for match in HTML_TAG.finditer(text):
        remove.update(range(match.start(), match.end()))
    for match in URL.finditer(text):
        end = match.end()
        while end > match.start() and text[end - 1] in ".,;!?":
            end -= 1
        # Preserve closing prose parentheses beyond any balanced URL parentheses.
        while (
            end > match.start()
            and text[end - 1] == ")"
            and text[match.start() : end].count(")") > text[match.start() : end].count("(")
        ):
            end -= 1
        if not set(range(match.start(), end)) <= remove:
            count += 1
        remove.update(range(match.start(), end))
        if (
            match.start() > 0
            and text[match.start() - 1] == "<"
            and end < len(text)
            and text[end] == ">"
        ):
            remove.update([match.start() - 1, end])
    keep = [index for index in range(len(text)) if index not in remove]
    return View(
        "".join(text[index] for index in keep),
        tuple(view.offsets[index] for index in keep),
        view.source_chars,
        view.complete,
        count,
    )


def source_span(view: View, value: str):
    """A match must map to contiguous original characters, never across omissions."""
    start = view.text.find(value)
    while start >= 0:
        offsets = view.offsets[start : start + len(value)]
        if (
            offsets
            and offsets[0] >= 0
            and all(b == a + 1 for a, b in zip(offsets, offsets[1:], strict=False))
        ):
            return [offsets[0], offsets[-1] + 1]
        start = view.text.find(value, start + 1)
    return None


def source_segments(view: View, value: str):
    """Map a literal model-view quote to ordered original spans, including removals."""
    start = view.text.find(value)
    while start >= 0:
        offsets = view.offsets[start : start + len(value)]
        if offsets and all(index >= 0 for index in offsets):
            segments = [[offsets[0], offsets[0] + 1]]
            for index in offsets[1:]:
                if index == segments[-1][1]:
                    segments[-1][1] += 1
                elif index > segments[-1][1]:
                    segments.append([index, index + 1])
                else:
                    return None
            return segments
        start = view.text.find(value, start + 1)
    return None


def model_view(text: str) -> View:
    """Complete URL-free inference view; never change retained/display source."""
    link = re.compile(r"!?\[[^\]\n]+\]\([^\n)]+\)")
    incidental = []
    for line in re.finditer(r"[^\n]+", text):
        if len(link.findall(line[0])) >= 2 and not re.sub(
            r"[\s|·—,<>-]+", "", link.sub("", line[0])
        ):
            incidental.append((line.start(), line.end()))
    return replace(
        without_urls(View(text, tuple(range(len(text))), len(text), True)),
        incidental_ranges=tuple(incidental),
    )


def view_windows(view: View, budget: int = 6000, overlap: int = 200):
    """Complete bounded windows with original offsets, without synthetic joins."""
    start = 0
    while start < len(view.text):
        end = min(len(view.text), start + budget)
        while len(view.text[start:end].encode()) > budget:
            end = start + max(1, (end - start) // 2)
        yield View(
            view.text[start:end],
            view.offsets[start:end],
            view.source_chars,
            True,
            incidental_ranges=view.incidental_ranges,
        )
        if end == len(view.text):
            break
        start = max(start + 1, end - overlap)
