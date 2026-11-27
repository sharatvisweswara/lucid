"""Plain-text title cleanup at extraction, generation and read boundaries."""

import re
from html import unescape
from html.entities import html5

_ENTITY = re.compile(r"&(#(?:[xX][0-9a-fA-F]+|[0-9]+)|[A-Za-z][A-Za-z0-9]+);")


def decode_title_entities(title: str) -> str:
    """Decode one HTML-entity layer without interpreting markup as HTML.

    Extractors and models can leave entities in otherwise plain-text titles.
    Apply this to derived/display titles, not original source evidence. Reads
    also clean historical titles without rewriting rows or rerunning inference.
    """

    def decode(match: re.Match) -> str:
        name = match[1]
        if not name.startswith("#") and name + ";" not in html5:
            return match[0]
        return unescape(match[0])

    # A title is plain text: bare ampersands/incomplete references are literal.
    return _ENTITY.sub(decode, title)
