"""Offline diagnostics only; literal support is not semantic accuracy."""

import argparse
import collections
import csv
import json
import re
from pathlib import Path

from preprocess import URL, View, source_segments, source_span


def strict_json(text):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate_json_key")
            out[key] = value
        return out

    return json.loads(text, object_pairs_hook=pairs)


def evaluate_entity(item, view, original, protocol):
    issues = []
    if not isinstance(item, dict) or set(item) != {"name", "type", "role", "evidence"}:
        return {"status": "invalid_shape", "raw": item}
    name, quote = item["name"], item["evidence"]
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        issues.append("invalid_name")
    if item["type"] not in protocol["types"]:
        issues.append("invalid_type")
    if item["role"] is not None and item["role"] not in protocol["roles"]:
        issues.append("invalid_role")
    if not isinstance(quote, str) or not quote or len(quote) > 600:
        issues.append("invalid_evidence")
    span = source_span(view, name) if isinstance(name, str) and name else None
    quote_span = source_span(view, quote) if isinstance(quote, str) and quote else None
    quote_segments = source_segments(view, quote) if isinstance(quote, str) and quote else None
    if span is None:
        issues.append("name_not_verbatim_in_view")
    if quote_segments is None:
        issues.append("quote_not_verbatim_in_view")
    if not isinstance(name, str) or not isinstance(quote, str) or not name or name not in quote:
        issues.append("name_not_in_quote")
    url_ranges = [(match.start(), match.end()) for match in URL.finditer(original)]
    occurrences = (
        list(re.finditer(re.escape(name), original)) if isinstance(name, str) and name else []
    )
    only_urls = bool(occurrences) and all(
        any(start <= match.start() and match.end() <= end for start, end in url_ranges)
        for match in occurrences
    )
    if only_urls:
        issues.append("all_name_occurrences_inside_urls")
    return {
        **item,
        "issues": issues,
        "original_span": span,
        "original_quote_span": quote_span,
        "original_quote_segments": quote_segments,
        "quote_transformed_by_removals": bool(quote_segments and len(quote_segments) > 1),
        "status": "grounded_occurrence" if not issues else "flagged",
        "semantic_accuracy": "not_adjudicated",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir", required=True, type=Path)
    args = parser.parse_args()
    root = args.private_dir
    rows = {row["case"]: row for row in json.loads((root / "inputs.private.json").read_text())}
    protocol = json.loads((root / "protocol.json").read_text())
    records = [json.loads(line) for line in (root / "raw.private.jsonl").read_text().splitlines()]
    attempts = {
        record["key"]: record
        for record in records
        if record["kind"] == "attempt" and record.get("status") != "interrupted"
    }
    completed = {
        (record["case"], record["arm"]): record
        for record in records
        if record["kind"] == "case_complete"
    }
    reports, summaries = [], []
    for arm in protocol["arms"]:
        outcomes = collections.Counter()
        issues = collections.Counter()
        total = grounded = u001 = 0
        for case, row in rows.items():
            result = completed.get((case, arm))
            if result is None:
                outcomes["not_completed"] += 1
                continue
            record = attempts.get(result.get("request_ref"))
            data = {
                "case": case,
                "arm": arm,
                "coverage": row["coverage"],
                "selected_classes": result.get("selected_classes"),
                "status": result["status"],
                "entities": [],
            }
            if result["status"] == "classification_unavailable":
                data["status"] = "classification_unavailable"
                outcomes[data["status"]] += 1
                reports.append(data)
                continue
            try:
                if result["status"] != "ok" or record is None:
                    raise ValueError("incomplete_or_failed")
                parsed = strict_json(record["response"]["message"]["content"])
                if (
                    not isinstance(parsed, dict)
                    or set(parsed) != {"entities"}
                    or not isinstance(parsed["entities"], list)
                    or len(parsed["entities"]) > 24
                ):
                    raise ValueError("invalid_response_shape")
                view_data = row["views"][result["view"]]
                view = View(
                    view_data["text"],
                    tuple(view_data["offsets"]),
                    len(row["text"]),
                    row["coverage"]["complete"],
                )
                data["entities"] = [
                    evaluate_entity(item, view, row["text"], protocol)
                    for item in parsed["entities"]
                ]
                data["status"] = "parsed"
                total += len(data["entities"])
                grounded += sum(
                    item["status"] == "grounded_occurrence" for item in data["entities"]
                )
                u001 += sum(
                    str(item.get("name", "")).casefold() == "u001" for item in data["entities"]
                )
                for item in data["entities"]:
                    issues.update(
                        item.get(
                            "issues", [item["status"]] if item["status"] == "invalid_shape" else []
                        )
                    )
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                data["status"] = "invalid_or_incomplete"
                data["code"] = str(exc)[:100]
            outcomes[data["status"]] += 1
            reports.append(data)
        summaries.append(
            {
                "arm": arm,
                "outcomes": dict(outcomes),
                "entity_candidates": total,
                "grounded_occurrences": grounded,
                "u001_candidates": u001,
                "flags": dict(issues),
            }
        )
    summary = {
        "documents": len(rows),
        "expected_model_case_results": len(rows) * len(protocol["arms"]),
        "observed_model_case_results": len(completed),
        "attempts": sum(record["kind"] == "attempt" for record in records),
        "summaries": summaries,
        "caveat": (
            "Grounding is an occurrence diagnostic, not entity precision, type"
            " accuracy, identity correctness or recall; no independent human "
            "gold exists."
        ),
    }
    (root / "analysis.private.json").write_text(
        json.dumps({"summary": summary, "results": reports}, ensure_ascii=False, indent=2) + "\n"
    )
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    with (root / "candidates.private.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow(["case", "arm", "name", "type", "role", "evidence", "issues"])
        for report in reports:
            for item in report["entities"]:
                writer.writerow(
                    [
                        report["case"],
                        report["arm"],
                        item.get("name"),
                        item.get("type"),
                        item.get("role"),
                        item.get("evidence"),
                        ";".join(item.get("issues", [])),
                    ]
                )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
