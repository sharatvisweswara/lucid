import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from analyze import analyze
from protocol import QUESTIONS, fingerprint, state_for
from test_protocol import record


class AnalysisTests(unittest.TestCase):
    def inputs(self, root):
        case = {
            "id": "P01-O",
            "pair_id": "P01",
            "documents": ["x", "y"],
            "mode": "original",
            "relation": "same_order",
            "hint": "different",
            "selection": "fixture",
            "label_basis": "Different IDs",
            "disjoint_source_references": True,
        }
        records = {"x": record(), "y": record("Order 456-1234567-1234567")}
        for value in records.values():
            value["evidence_generation"] = "fixture-source-generation"
        states = {direction: state_for(case, records, direction) for direction in ["AB", "BA"]}
        dataset = {
            "cases": [case],
            "records": records,
            "selection": {"pairs": [case]},
            "model_inputs": {case["id"]: states},
        }
        requests = []
        for orientation in ["AB", "BA"]:
            for question, instructions in QUESTIONS.items():
                requests.append(
                    {
                        "case_id": case["id"],
                        "orientation": orientation,
                        "question": question,
                        "score": 0.01 if question == "different" else 0.99,
                        "input_sha256": fingerprint(
                            {"state": states[orientation], "instructions": instructions}
                        ),
                        "status": "ok",
                        "seconds": 1,
                        "raw": {"usage": {"input_tokens": 100}},
                    }
                )
        raw = {
            "dataset_sha256": fingerprint(dataset),
            "status": "complete",
            "requests": requests,
            "rubric": QUESTIONS,
            "classifier": {"model": "fixture"},
            "elapsed_seconds": 6,
        }
        for name, value in [("dataset.json", dataset), ("raw-results.json", raw)]:
            (root / name).write_text(json.dumps(value))
        (root / "resources.jsonl").write_text(json.dumps({"free_percent": 50}) + "\n")
        return raw

    def test_model_match_despite_identifier_conflict_stays_review_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.inputs(root)
            with contextlib.redirect_stdout(io.StringIO()):
                analyze(root)
            review = json.loads((root / "review-suggestions.json").read_text())[0]
            self.assertEqual(review["review_tag"], "Possible match — review")
            self.assertFalse(review["may_confirm"])
            self.assertEqual(review["action"], "review_only")
            self.assertIn("blocked", review["original_reference_guard"])
            self.assertEqual(
                json.loads((root / "analysis.json").read_text())["decisions_written"], 0
            )

    def test_refuses_raw_results_with_changed_model_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = self.inputs(root)
            raw["requests"][0]["input_sha256"] = "changed"
            (root / "raw-results.json").write_text(json.dumps(raw))
            with self.assertRaisesRegex(AssertionError, "request_input_changed"):
                analyze(root)
            self.assertFalse((root / "analysis.json").exists())


if __name__ == "__main__":
    unittest.main()
