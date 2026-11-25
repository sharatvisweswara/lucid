"""Builder contracts and bounded, source-supported comparison primitives."""

import unicodedata
from dataclasses import dataclass

from hermione.understanding.evidence import fingerprint


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


@dataclass(frozen=True)
class Builder:
    id: str
    revision: str
    class_id: str
    predicate: str
    label: str
    scope_field: str
    reference_field: str
    child_field: str
    child_identity_fields: tuple[str, ...]
    time_fields: tuple[str, ...]
    event_field: str
    # Only these explicitly named source statuses constitute a contradiction.
    incompatible_events: tuple[tuple[str, str], ...] = ()

    def supported(self, row, path):
        root = path.split("/")[0]
        if (
            row.get("origin") == "user_assertion"
            and row.get("field_origins", {}).get(root) == "user"
        ):
            return True
        if not row.get("support", {}).get(path):
            return False
        validation = row.get("validation", {}).get(path, {}).get("status")
        return validation in {None, "supported", "transformed"}

    def observation(self, row):
        """Keep lexical values and their origin alongside normalized candidate keys."""
        values = row["values"]
        fields = [self.scope_field, self.reference_field, *self.time_fields, self.event_field]
        accepted = {
            key: values.get(key) for key in fields if values.get(key) and self.supported(row, key)
        }
        child_keys = []
        for index, child in enumerate(values.get(self.child_field, [])):
            parts = {
                key: normalized(child.get(key))
                for key in self.child_identity_fields
                if child.get(key) and self.supported(row, f"{self.child_field}/{index}/{key}")
            }
            if parts:
                child_keys.append(fingerprint(parts))
        details = {}
        for key, value in values.items():
            if key == "evidence":
                continue
            if isinstance(value, list):
                details[key] = [
                    {
                        field: content if self.supported(row, f"{key}/{index}/{field}") else None
                        for field, content in child.items()
                    }
                    for index, child in enumerate(value)
                ]
            else:
                details[key] = value if self.supported(row, key) else None
        scope = normalized(accepted.get(self.scope_field))
        reference = unicodedata.normalize("NFC", accepted.get(self.reference_field) or "").strip()
        times = {key: normalized(accepted[key]) for key in self.time_fields if accepted.get(key)}
        support = {
            key: value
            for key, value in row.get("support", {}).items()
            if key in accepted or key.startswith(self.child_field + "/")
        }
        features = {
            "scope": scope,
            "reference": reference,
            "children": sorted(set(child_keys)),
            "times": times,
            "event": normalized(accepted.get(self.event_field)),
        }
        # Missing reference is allowed for carefully bounded fuzzy suggestions. Exact
        # supporting anchors identify that particular observation without array position.
        identity_anchors = []
        for path, values in support.items():
            if (
                path == self.scope_field
                or path in self.time_fields
                or path.startswith(self.child_field + "/")
            ):
                identity_anchors.extend(
                    fingerprint({"field": path.split("/")[-1], "anchor": anchor})
                    for anchor in values
                )
        discriminator = reference or fingerprint({"anchors": sorted(set(identity_anchors))})
        return {
            "features": features,
            "lexical": accepted,
            "details": details,
            "support": support,
            "field_origins": row.get("field_origins", {}),
            "identity_key": fingerprint([scope, discriminator]) if scope else None,
            "missing": [
                name
                for name, value in [(self.scope_field, scope), (self.reference_field, reference)]
                if not value
            ],
        }

    def compare(self, left, right):
        a, b = left["features"], right["features"]
        if not a["scope"] or a["scope"] != b["scope"]:
            return None
        if a["reference"] and b["reference"] and a["reference"] != b["reference"]:
            return None
        reasons, missing = [], []
        if a["reference"] and a["reference"] == b["reference"]:
            reasons = ["same_supported_scope", "same_supported_reference"]
            kind = "reference"
        else:
            # A name, amount, class, status or date alone cannot suggest identity.
            common_items = set(a["children"]) & set(b["children"])
            common_times = {
                key for key, value in a["times"].items() if b["times"].get(key) == value
            }
            if not common_items or not common_times:
                return None
            reasons = ["same_supported_scope", "matching_item_details", "matching_reported_time"]
            missing = ["reference_missing"]
            kind = "similarity"
        contradictions = []
        for first, second in self.incompatible_events:
            if {a["event"], b["event"]} == {first, second} and a["event"] != b["event"]:
                contradictions.append("different_reported_outcomes")
        return {
            "kind": kind,
            "reasons": reasons,
            "contradictions": contradictions,
            "missing": missing,
            "builder_revision": self.revision,
        }

    def event(self, observation):
        values = observation["lexical"]
        # Preserve date strings, with their semantic role; never parse an ambiguous
        # locale/date into fabricated ordering precision.
        return {
            "status": values.get(self.event_field),
            "times": [
                {"role": key, "value": values[key]} for key in self.time_fields if values.get(key)
            ],
            "scope": values.get(self.scope_field),
            "reference": values.get(self.reference_field),
        }
