"""Conservative evidence checks for automatically extracted named entities.

These checks apply at the extraction boundary, not to manually curated graph
names or aliases. URL destinations are transport data, not evidence of a named
subject; visible link labels remain useful evidence.
"""

import html
import re
import unicodedata

from hermione.graph.names import entity_name_key

_URL = re.compile(r"(?:\b(?:https?|ftp)://|\bwww\.|\bmailto:|\btel:)[^\s<>\"']+", re.I)
_ESCAPE = re.compile(r"\\(?:u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|x[0-9a-fA-F]{2})")
_PERCENT_ESCAPE = re.compile(r"(?:%[0-9a-fA-F]{2})+")
_HTML_ENTITY = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]+);")
_INLINE_LINK = re.compile(r"!?\[([^\]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)")
_REFERENCE_LINK = re.compile(r"\[([^\]\n]+)\]\[[^\]\n]*\]")
_REFERENCE_DEFINITION = re.compile(r"^ {0,3}\[[^\]\n]+\]:[^\n]*", re.M)
_HTML_TAG = re.compile(r"<[^>\n]+>")


def _is_control(char: str) -> bool:
    return unicodedata.category(char) in {"Cc", "Cf", "Cs"}


def _decode_html_entity(match: re.Match) -> str:
    decoded = html.unescape(match.group())
    # Some invalid numeric references disappear in html.unescape; keep a word
    # boundary so a control artifact cannot join two unrelated name fragments.
    return "".join(" " if _is_control(char) else char for char in decoded) or " "


def entity_evidence_text(text: str) -> str:
    """Return readable source evidence without links, encodings or controls.

    Do not decode URL payloads into prose. Apply this before truncating the
    extraction input so a long tracking URL cannot consume the prose budget.
    """
    text = _HTML_ENTITY.sub(_decode_html_entity, text)
    text = _REFERENCE_DEFINITION.sub(" ", text)
    text = _INLINE_LINK.sub(r"\1", text)
    text = _REFERENCE_LINK.sub(r"\1", text)
    text = _URL.sub(" ", text)
    text = _HTML_TAG.sub(" ", text)
    text = _ESCAPE.sub(" ", text)
    text = _PERCENT_ESCAPE.sub(" ", text)
    return "".join(" " if _is_control(char) and char not in "\n\r\t" else char for char in text)


def valid_extracted_name(name: str) -> bool:
    """Reject transport artifacts and phone/number-only values, not code names."""
    return (
        bool(name.strip())
        and any(char.isalpha() for char in name)
        and not any(_is_control(char) for char in name)
        and not _URL.search(name)
        and not _ESCAPE.search(name)
        and not _PERCENT_ESCAPE.search(name)
    )


def name_has_evidence(name: str, evidence: str) -> bool:
    """Require an explicit whole-name mention, allowing case/width/space variants.

    Deliberately avoid fuzzy matching and alias inference: the model may not
    invent canonical spellings absent from the input it was actually shown.
    """
    key = entity_name_key(name)
    return re.search(rf"(?<!\w){re.escape(key)}(?!\w)", entity_name_key(evidence)) is not None
