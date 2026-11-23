"""Immutable analysis inputs; generated display text is never source evidence."""

import hashlib
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hermione.ingest.acquire import AcquiredContent
    from hermione.ingest.normalize import NormalizedDocument


def fingerprint(value: object) -> str:
    encoded = json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def canonical_fingerprint(value: dict) -> str:
    # Docling uses its temporary input filename as the document name/origin.
    # Those acquisition labels must not make identical source content look new.
    value = {key: item for key, item in value.items() if key != "name"}
    if isinstance(value.get("origin"), dict):
        value["origin"] = {key: item for key, item in value["origin"].items() if key != "filename"}
    return fingerprint(value)


@dataclass(frozen=True)
class TextPart:
    id: str
    text: str
    pointer: str
    author: str | None = None
    timestamp: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "pointer": self.pointer,
            "author": self.author,
            "timestamp": self.timestamp,
        }


@dataclass(frozen=True)
class SourceEnvelope:
    source: str
    title: str
    raw_sha256: str
    structured: dict
    parts: tuple[TextPart, ...]
    declared_classes: tuple[str, ...] = ()
    coverage: dict = field(default_factory=dict)
    representation: str = "deterministic-text-v1"
    canonical_sha256: str | None = None
    assertions: dict = field(default_factory=dict)
    locations: tuple[dict, ...] = ()

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "source": self.source,
            "title": self.title,
            "raw_sha256": self.raw_sha256,
            "structured": self.structured,
            "parts": [part.to_dict() for part in self.parts],
            "declared_classes": list(self.declared_classes),
            "coverage": self.coverage,
            "representation": self.representation,
            "canonical_sha256": self.canonical_sha256,
            "assertions": self.assertions,
            "locations": list(self.locations),
        }

    @property
    def generation(self) -> str:
        return fingerprint(self.to_dict())

    @property
    def analysis_text(self) -> str:
        sections = [f"Source title: {self.title}"]
        if self.structured:
            sections.append(
                "Source fields:\n"
                + json.dumps(self.structured, ensure_ascii=False, sort_keys=True)
            )
        sections.extend(f"[{part.id}]\n{part.text}" for part in self.parts if part.text)
        return "\n\n".join(sections)

    @classmethod
    def from_dict(cls, data: dict) -> "SourceEnvelope":
        if data.get("version") != 1:
            raise ValueError("Unsupported source envelope version")
        return cls(
            source=data["source"],
            title=data["title"],
            raw_sha256=data["raw_sha256"],
            structured=data["structured"],
            parts=tuple(TextPart(**p) for p in data["parts"]),
            declared_classes=tuple(data["declared_classes"]),
            coverage=data["coverage"],
            representation=data["representation"],
            canonical_sha256=data["canonical_sha256"],
            assertions=data["assertions"],
            locations=tuple(data["locations"]),
        )


def build_envelope(
    acquired: "AcquiredContent", normalized: "NormalizedDocument", *, source: str
) -> SourceEnvelope:
    """Snapshot only adapter-allowlisted fields, before any generative cleanup."""
    parts = acquired.text_parts
    if parts is None:
        text = (
            acquired.raw_bytes.decode("utf-8", errors="replace")
            if acquired.content_type in {"text/plain", "text/markdown"}
            else normalized.markdown
        )
        parts = (TextPart(id="body", text=text, pointer="/body"),)
    if len({part.id for part in parts}) != len(parts):
        raise ValueError("Source part identifiers must be unique")
    envelope = SourceEnvelope(
        source=source,
        title=acquired.title,
        raw_sha256=hashlib.sha256(acquired.raw_bytes).hexdigest(),
        structured=acquired.structured,
        parts=tuple(parts),
        declared_classes=tuple(acquired.declared_classes),
        coverage=acquired.coverage,
        assertions=acquired.assertions,
        locations=structure_locations(normalized.canonical_json, tuple(parts)),
        canonical_sha256=(
            canonical_fingerprint(normalized.canonical_json)
            if normalized.canonical_json is not None
            else None
        ),
    )
    # Detach all mutable adapter dictionaries before persisting or using a snapshot.
    return SourceEnvelope.from_dict(json.loads(json.dumps(envelope.to_dict(), allow_nan=False)))


def structure_locations(canonical: dict | None, parts: tuple[TextPart, ...]) -> tuple[dict, ...]:
    """Bind unambiguous canonical text/table spans to their parsed page numbers."""
    if not canonical:
        return ()
    nodes = []
    for index, node in enumerate(canonical.get("texts", [])):
        if isinstance(node, dict):
            nodes.append((node.get("text"), node.get("prov", []), f"/texts/{index}"))
    for index, table in enumerate(canonical.get("tables", [])):
        if not isinstance(table, dict):
            continue
        for cell_index, cell in enumerate((table.get("data") or {}).get("table_cells", [])):
            nodes.append(
                (
                    cell.get("text"),
                    table.get("prov", []),
                    f"/tables/{index}/data/table_cells/{cell_index}",
                )
            )
    results = []
    for value, provenance, pointer in nodes:
        if not isinstance(value, str) or not value:
            continue
        pages = sorted(
            {
                item["page_no"]
                for item in provenance
                if isinstance(item, dict) and type(item.get("page_no")) is int
            }
        )
        if not pages:
            continue
        for part in parts:
            start = part.text.find(value)
            if start >= 0 and part.text.find(value, start + 1) < 0:
                results.append(
                    {
                        "part_id": part.id,
                        "start": start,
                        "end": start + len(value),
                        "pages": pages,
                        "pointer": pointer,
                    }
                )
    return tuple(results)
