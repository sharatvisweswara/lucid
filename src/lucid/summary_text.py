"""Pure output cleanup for summaries, never for source bodies or citations.

Use at generation and read boundaries: historical summaries need no migration or
regeneration, and reads must not rewrite stored content. Keep link labels and
Markdown layout while removing destinations. Text without links is unchanged.
"""

import html
import re

_URL = re.compile(
    r"(?i)(?<![^\W_])(?:(?:https?|ftp):(?:\\?/){2}|www\.|mailto:|tel:)"
    r"[^\s<>\[\]{}\"'`]+"
)
_HTML_LINK = re.compile(
    r"(?is)<\s*/?\s*(?:a|img|area|link)\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>"
    r"|&lt;\s*/?\s*(?:a|img|area|link)\b.*?&gt;"
)
_ALT = re.compile(r"""(?is)\balt\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")
_REFERENCE = re.compile(
    r"(?m)^ {0,3}\[([^\]\n]+)\]:[ \t]*(?:\n[ \t]*)?"
    r"(?:<[^>\n]+>|[^\s]+)"
    r"""(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^\n]*\)))?[ \t]*"""
    r"""(?:\n[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^\n]*\))[ \t]*)?(?:\n|$)"""
)


def _delimited(text: str, start: int, opening: str, closing: str) -> tuple[str, int] | None:
    """Read balanced Markdown delimiters, including model-escaped wrappers."""
    escaped = text.startswith("\\" + opening, start)
    left, right = ("\\" + opening, "\\" + closing) if escaped else (opening, closing)
    if not text.startswith(left, start):
        return None
    pos = content_start = start + len(left)
    depth = 1
    while pos < len(text):
        if text.startswith(right, pos):
            depth -= 1
            if depth == 0:
                return text[content_start:pos], pos + len(right)
            pos += len(right)
        elif text.startswith(left, pos):
            depth += 1
            pos += len(left)
        elif text[pos] == "\\":
            pos += 2
        elif opening == "(" and text[pos] == "<":
            # Angle-wrapped destinations may contain unbalanced parentheses.
            angle_end = text.find(">", pos + 1)
            if angle_end == -1:
                return None
            pos = angle_end + 1
        elif opening == "(" and text[pos] in "\"'" and text[pos - 1].isspace():
            # A title can contain parentheses without closing the destination.
            quote = text[pos]
            pos += 1
            while pos < len(text) and text[pos] != quote:
                pos += 2 if text[pos] == "\\" else 1
            pos += 1
        else:
            pos += 1
    return None


def _reference_key(label: str) -> str:
    return " ".join(label.split()).casefold()


def _markdown_labels(text: str, references: set[str]) -> str:
    parts: list[str] = []
    pos = 0
    while pos < len(text):
        label_start = pos + 1 if text[pos] == "!" else pos
        label = _delimited(text, label_start, "[", "]")
        if label is not None:
            label_text, end = label
            after = end
            while after < len(text) and text[after].isspace():
                after += 1
            destination = _delimited(text, after, "(", ")")
            reference = _delimited(text, after, "[", "]")
            if (
                reference is not None
                and _reference_key(reference[0] or label_text) not in references
            ):
                reference = None
            if destination is not None or reference is not None:
                parts.append(_markdown_labels(label_text, references))
                pos = (destination or reference)[1]
                continue
            if _reference_key(label_text) in references:
                parts.append(label_text)
                pos = end
                continue
        parts.append(text[pos])
        # An escaped non-link bracket must not be parsed again as an opening.
        if text[pos] == "\\" and pos + 1 < len(text):
            pos += 1
            parts.append(text[pos])
        pos += 1
    return "".join(parts)


def clean_summary_text(text: str | None) -> str | None:
    """Remove summary links while retaining their human-readable labels.

    Recognizes inline/reference Markdown, autolinks, bare web/mail/phone URLs,
    HTML anchors/images, and escaped Markdown/HTML wrappers. This is output
    hygiene, not summarization: it does not infer facts, shorten prose, or alter
    the underlying document. Empty link-only output becomes ``None``.
    """
    if text is None:
        return None

    references = {_reference_key(m[1]) for m in _REFERENCE.finditer(text)}
    cleaned = _REFERENCE.sub("", text)
    cleaned = _markdown_labels(cleaned, references)

    def html_label(match: re.Match) -> str:
        tag = html.unescape(match[0])
        if re.match(r"(?is)<\s*(?:img|area)\b", tag):
            alt = _ALT.search(tag)
            return html.unescape(next(v for v in alt.groups() if v is not None)) if alt else ""
        return ""

    cleaned = _HTML_LINK.sub(html_label, cleaned)
    # A marker lets us repair only whitespace adjacent to removed URLs, leaving
    # indentation, line breaks, tables, and unrelated punctuation untouched.
    marker = "\x00"
    while marker in cleaned:
        marker += "\x00"

    for left, right in (("<", ">"), ("\\<", "\\>"), ("&lt;", "&gt;")):
        autolink = (
            re.escape(left)
            + r"(?:(?:https?|ftp):(?:\\?/){2}|www\.|mailto:|tel:)[^<>]*?"
            + re.escape(right)
        )
        cleaned = re.sub(autolink, lambda _: marker, cleaned, flags=re.IGNORECASE)

    def omit_url(match: re.Match) -> str:
        url = match[0]
        suffix = ""
        while url:
            last = url[-1]
            if last in ".,!?;:" or (last == ")" and url.count(")") > url.count("(")):
                suffix = last + suffix
                url = url[:-1]
            else:
                break
        for delimiter in ("**", "__", "~~", "*", "_"):
            if cleaned[: match.start()].endswith(delimiter) and url.endswith(delimiter):
                url = url[: -len(delimiter)]
                suffix = delimiter + suffix
                break
        return marker + suffix

    cleaned = _URL.sub(omit_url, cleaned)
    # Autolinks have no label. Also remove empty wrappers around bare URLs.
    for left, right in (
        ("<", ">"),
        ("(", ")"),
        ("[", "]"),
        ("{", "}"),
        ("&lt;", "&gt;"),
        ('"', '"'),
        ("'", "'"),
        ("`", "`"),
        ("**", "**"),
        ("__", "__"),
        ("~~", "~~"),
        ("*", "*"),
        ("_", "_"),
    ):
        cleaned = cleaned.replace(left + marker + right, marker)
    cleaned = cleaned.replace("\\" + marker, marker)

    def omit_marker(match: re.Match) -> str:
        before = cleaned[match.start() - 1] if match.start() else "\n"
        after = cleaned[match.end()] if match.end() < len(cleaned) else "\n"
        if before == "\n" or after == "\n" or after in ".,!?;:)]}" or before in "([{":
            return ""
        return " " if " " in match[0] or "\t" in match[0] else ""

    cleaned = re.sub(r"(?:[ \t]*" + re.escape(marker) + r")+[ \t]*", omit_marker, cleaned)
    if cleaned == text:
        return text
    return cleaned.strip("\r\n") if cleaned.strip() else None
