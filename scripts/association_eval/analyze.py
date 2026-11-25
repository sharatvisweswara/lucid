"""Reanalyze saved native scores into review-only artifacts; never invoke a model."""

import collections
import json
import os
import statistics
import sys
from pathlib import Path

from protocol import QUESTIONS, fingerprint, review_tag


def esc(value):
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def analyze(root):
    data = json.loads((root / "dataset.json").read_text())
    raw = json.loads((root / "raw-results.json").read_text())
    assert raw["dataset_sha256"] == fingerprint(data), "dataset_changed"
    assert raw["status"] == "complete", "run_not_complete"
    assert raw["rubric"] == QUESTIONS, "rubric_changed"
    entries = {}
    for row in raw["requests"]:
        state = data["model_inputs"][row["case_id"]][row["orientation"]]
        assert row["input_sha256"] == fingerprint(
            {"state": state, "instructions": raw["rubric"][row["question"]]}
        ), "request_input_changed"
        if row["status"] == "ok":
            entries[row["case_id"], row["orientation"], row["question"]] = row
    reviews, groups = [], collections.defaultdict(collections.Counter)
    for case in data["cases"]:
        orientations = []
        for orientation in ["AB", "BA"]:
            values = {
                key: entries[case["id"], orientation, key]["score"]
                for key in QUESTIONS
                if (case["id"], orientation, key) in entries
            }
            orientations.append(values)
        tag = review_tag(orientations)
        complete = all(set(row) == set(QUESTIONS) for row in orientations)
        delta = (
            {key: abs(orientations[0][key] - orientations[1][key]) for key in QUESTIONS}
            if complete
            else {}
        )
        partial = any(
            not record["coverage"]["complete_retained_view"]
            for record in [
                data["model_inputs"][case["id"]]["AB"]["A"],
                data["model_inputs"][case["id"]]["AB"]["B"],
            ]
        )
        item = {
            **case,
            "scores_AB": orientations[0],
            "scores_BA": orientations[1],
            "order_delta": delta,
            "review_tag": tag,
            "partial_retained_view": partial,
            "action": "review_only",
            "may_confirm": False,
            "original_reference_guard": "Different source IDs: identity auto-confirmation blocked"
            if case["disjoint_source_references"]
            else "No conflict established by this lexical audit",
        }
        reviews.append(item)
        groups[case["mode"] + "/" + case["selection"] + "/" + case["hint"]][tag] += 1
    timing = [r["seconds"] for r in raw["requests"]]
    usage = [r["raw"]["usage"]["input_tokens"] for r in raw["requests"] if r["status"] == "ok"]
    resources = [json.loads(line) for line in (root / "resources.jsonl").read_text().splitlines()]
    memory = [r["free_percent"] for r in resources if "free_percent" in r]
    result = {
        "status": "complete_review_only",
        "pair_families": len(data["selection"]["pairs"]),
        "source_emails": len(data["records"]),
        "case_views": len(reviews),
        "successful_judgments": len(entries),
        "attempts": len(raw["requests"]),
        "failed_attempts": sum(r["status"] != "ok" for r in raw["requests"]),
        "review_tags": dict(collections.Counter(r["review_tag"] for r in reviews)),
        "grouped_tags": {key: dict(counts) for key, counts in sorted(groups.items())},
        "partial_retained_views": sum(r["partial_retained_view"] for r in reviews),
        "order_sensitive_views": sum(
            max(r["order_delta"].values(), default=0) >= 0.25 for r in reviews
        ),
        "max_order_delta": max(
            (max(r["order_delta"].values(), default=0) for r in reviews), default=0
        ),
        "native_usage_range": [min(usage), max(usage)] if usage else None,
        "request_seconds": {
            "median": statistics.median(timing),
            "p95": sorted(timing)[min(len(timing) - 1, int(len(timing) * 0.95))],
            "max": max(timing),
        },
        "elapsed_seconds": raw["elapsed_seconds"],
        "sampled_memory_free_percent": [min(memory), max(memory)] if memory else None,
        "headroom_pause_samples": sum(r.get("paused_for_headroom", False) for r in resources),
        "model": raw["classifier"],
        "decisions_written": 0,
        "notes": [
            "Independent native scores; not calibrated real-world probabilities.",
            "Repeated pair views/orientations and templates are correlated, "
            "not independent test samples.",
            "Reference hiding is a controlled intervention on real emails, "
            "not naturally missing information.",
            "Only ten pair families have personal confirmations; other hints are provisional.",
            "Document-pair existence is not object-by-object alignment or a transitive group.",
        ],
    }
    controlled = collections.defaultdict(list)
    for row in reviews:
        if row["selection"] != "natural_reference_sparse_or_noncommerce":
            controlled[row["mode"] + "/" + row["hint"]].append(row)
    result["controlled_score_summary"] = {
        key: {
            "cases": len(rows),
            "scores": {
                question: {
                    "median": statistics.median(
                        (row["scores_AB"][question] + row["scores_BA"][question]) / 2
                        for row in rows
                    ),
                    "min": min(
                        (row["scores_AB"][question] + row["scores_BA"][question]) / 2
                        for row in rows
                    ),
                    "max": max(
                        (row["scores_AB"][question] + row["scores_BA"][question]) / 2
                        for row in rows
                    ),
                }
                for question in QUESTIONS
                if all(
                    set(row["scores_AB"]) == set(QUESTIONS)
                    and set(row["scores_BA"]) == set(QUESTIONS)
                    for row in rows
                )
            },
        }
        for key, rows in sorted(controlled.items())
    }
    for name, value in [("analysis.json", result), ("review-suggestions.json", reviews)]:
        path = root / name
        path.write_text(json.dumps(value, indent=2, ensure_ascii=False))
        path.chmod(0o600)
    lines = [
        "# D3 fuzzy email-pair spike",
        "",
        "## What this contains",
        "",
        f"{len(data['selection']['pairs'])} real email-pair families from "
        f"{len(data['records'])} retained originals, evaluated as {len(reviews)} views. "
        "Nothing was added to Hermione's connections or confirmations.",
        "",
        "The original-reference controls and explicitly reference-hidden versions are separate. "
        "Reference-hidden inputs are interventions on real emails, not emails that originally "
        "lacked an ID. Both sides use an explicit hidden-reference marker; that intervention "
        "is harder than many one-sided missing-ID cases and the shared marker may itself "
        "affect model behavior. Five natural sparse/non-commerce cases broaden the check. "
        "The ten previously confirmed pairs are identified; other expected labels are "
        "preliminary source-review hints.",
        "",
        "D3 assessed same object, different objects, and sufficient evidence independently "
        "in both A/B orders. Scores below are native outputs, not calibrated match "
        "probabilities. Review tags use cutoffs frozen before inference (0.8/0.2, "
        "order-delta flag 0.25). They never grant permission to confirm.",
        "",
        "## Run",
        "",
        f"- Successful judgments: {len(entries)}; failed attempts: {result['failed_attempts']}.",
        f"- Runtime: {result['elapsed_seconds']:.1f}s; "
        f"median request {result['request_seconds']['median']:.3f}s.",
        f"- Native input usage: {result['native_usage_range']} tokens; alias context 8192.",
        f"- Sampled memory headroom: {result['sampled_memory_free_percent']}% free.",
        f"- Explicit excerpts: {result['partial_retained_views']} views. "
        "Other MIME parts/attachments remain outside retained-source coverage.",
        "",
        "## Results by view",
        "",
        "| View / selection / hint | Review tags |",
        "|---|---|",
    ]
    for group, tags in result["grouped_tags"].items():
        lines.append(f"| {esc(group)} | {esc(tags)} |")
    lines += [
        "",
        "## Pair assessments",
        "",
        "A/B shows the two source orders. Click the pair ID for original evidence. "
        "Different source references remain a hard identity constraint even when the "
        "ID-hidden model scores suggest a match.",
        "",
        "| Pair / view | Initial hint | Same A/B | Different A/B | Enough A/B | "
        "Review suggestion | Coverage |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in reviews:

        def values(key, row=row):
            return "/".join(
                f"{row['scores_' + direction].get(key, float('nan')):.3f}"
                for direction in ["AB", "BA"]
            )

        lines.append(
            "| "
            + " | ".join(
                [
                    f"[{row['id']}](pairs.md#{row['pair_id'].lower()})",
                    row["hint"],
                    values("same"),
                    values("different"),
                    values("sufficient"),
                    esc(row["review_tag"]),
                    "Excerpt" if row["partial_retained_view"] else "Full retained view",
                ]
            )
            + " |"
        )
    lines += [
        "",
        "## Review",
        "",
        "For each candidate, decide Match, Different or Not enough information after reading "
        "the originals. Hints are not substitutes for your review. No score threshold or "
        "model result has been wired into confirmation policies.",
        "",
        "Raw responses, exact frozen model inputs, source envelopes, model receipt, "
        "timings and resource samples are saved alongside this report. Analysis can be "
        "changed without another inference run.",
    ]
    (root / "review.md").write_text("\n".join(lines) + "\n")
    (root / "review.md").chmod(0o600)
    evidence = [
        "# Original source-pair evidence",
        "",
        "These are retained original email titles, headers and URL-free original text. "
        "Generated document display titles and summaries are not used. Full unaltered "
        "envelopes remain in sources.json/dataset.json; exact D3 inputs are in "
        "dataset.json model_inputs.",
        "",
    ]
    for pair in data["selection"]["pairs"]:
        evidence += [
            f"## {pair['pair_id']}",
            "",
            f"Relation: {pair['relation']}. Preliminary hint: {pair['hint']}.",
            "",
            pair["label_basis"],
            "",
        ]
        for key in pair["documents"]:
            record = data["records"][key]
            source = record["source"]
            from hermione.understanding.views import model_view

            text = model_view("\n".join(p["text"] for p in source["parts"])).text
            evidence += [
                f"### {source['title'].replace(chr(13), ' ').replace(chr(10), ' ')}",
                "",
                f"Document: `{key}`; source generation: `{record['evidence_generation']}`.",
                "",
                "````text",
                json.dumps(source["structured"], ensure_ascii=False, indent=2),
                text,
                "````",
                "",
            ]
    (root / "pairs.md").write_text("\n".join(evidence) + "\n")
    (root / "pairs.md").chmod(0o600)
    print(json.dumps(result))


if __name__ == "__main__":
    os.umask(0o077)
    analyze(Path(sys.argv[1]))
