"""Freeze private source transformations and a predeclared bounded pair dataset."""

import json
import os
import re
import sys
from pathlib import Path

from protocol import REFERENCE, VERSION, fingerprint, state_for

from hermione.understanding.views import model_view


def prepare(root):
    spec = json.loads((root / "selection-spec.json").read_text())
    source = json.loads((root / "sources.json").read_text())
    records = source["records"]
    confirmations = {tuple(row["documents"]): row for row in source["current_confirmations"]}
    cases = []
    for pair in spec["pairs"]:
        refs = []
        for key in pair["documents"]:
            text = model_view("\n".join(p["text"] for p in records[key]["source"]["parts"])).text
            refs.append(set(REFERENCE.findall(text)))
        if (
            pair["relation"] == "same_order"
            and pair["selection"] != "natural_reference_sparse_or_noncommerce"
        ):
            assert all(refs), "order_control_missing_source_reference"
            if pair["hint"] == "same":
                assert refs[0] & refs[1], "positive_source_reference_mismatch"
            else:
                assert not refs[0] & refs[1], "negative_source_reference_overlap"
        current = confirmations.get(tuple(sorted(pair["documents"])))
        if pair["selection"] == "prior_user_confirmed_exact_pair":
            assert current and current["origin"] == "user", "confirmation_changed_before_freeze"
        modes = (
            ["original", "references_hidden"]
            if pair["relation"] == "same_order" and all(refs)
            else ["original"]
        )
        for mode in modes:
            case = {
                **pair,
                "id": pair["pair_id"] + ("-H" if mode == "references_hidden" else "-O"),
                "mode": mode,
                "reference_overlap": sorted(refs[0] & refs[1]),
                "disjoint_source_references": bool(all(refs) and not refs[0] & refs[1]),
                "personal_confirmation_at_freeze": bool(current and current["origin"] == "user"),
            }
            cases.append(case)
    assert len(cases) == 57 and len(records) == 42
    dataset = {
        "rubric_version": VERSION,
        "cases": cases,
        "records": records,
        "selection": spec,
        "baseline_counts": source["baseline_counts"],
    }
    dataset["model_inputs"] = {}
    for case in cases:
        a, b = state_for(case, records, "AB"), state_for(case, records, "BA")
        dataset["model_inputs"][case["id"]] = {"AB": a, "BA": b}
        assert a["A"] == b["B"] and a["B"] == b["A"]
        if case["mode"] == "references_hidden":
            assert not REFERENCE.search(json.dumps(a)), "reference_ablation_leak"
        assert not re.search(r"https?://|www\.", json.dumps(a), re.I), "url_in_model_input"
    path = root / "dataset.json"
    path.write_text(json.dumps(dataset, indent=2, ensure_ascii=False))
    path.chmod(0o600)
    receipt = {
        "dataset_sha256": fingerprint(dataset),
        "cases": len(cases),
        "documents": len(records),
        "maximum_requests": len(cases) * 6,
        "frozen_before_inference": True,
        "all_order_controls_source_checked": True,
        "user_confirmed_pair_families": sum(
            p["selection"] == "prior_user_confirmed_exact_pair" for p in spec["pairs"]
        ),
    }
    (root / "freeze.json").write_text(json.dumps(receipt, indent=2))
    (root / "freeze.json").chmod(0o600)
    print(json.dumps(receipt))


if __name__ == "__main__":
    os.umask(0o077)
    prepare(Path(sys.argv[1]))
