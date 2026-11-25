import json
import unittest

from protocol import QUESTIONS, REFERENCE, hidden, review_tag, score, state_for


def record(body="Merchant: Example Shop. Order: 123-1234567-1234567. Item: a mug."):
    return {
        "source": {
            "title": "Original title",
            "structured": {"from": "shop@example.test", "date": "Today"},
            "parts": [{"id": "body", "text": body}],
            "coverage": {},
            "representation": "retained-original",
        },
        "observations": [{"order_id": "123-1234567-1234567", "items": [{"name": "a mug"}]}],
    }


class ProtocolTests(unittest.TestCase):
    def test_masks_all_nested_reference_copies_without_touching_originals(self):
        values = {"id": "123-1234567-1234567", "items": [{"text": "123-1234567-1234567"}]}
        masked = hidden(values)
        self.assertIsNone(REFERENCE.search(json.dumps(masked)))
        self.assertIn("123-1234567-1234567", json.dumps(values))

    def test_reverses_same_evidence_without_labels_or_confirmation_leakage(self):
        records = {"x": record(), "y": record("Other original source")}
        case = {
            "documents": ["x", "y"],
            "relation": "same_order",
            "mode": "references_hidden",
            "hint": "same",
            "personal_confirmation_at_freeze": True,
        }
        a, b = state_for(case, records, "AB"), state_for(case, records, "BA")
        self.assertEqual(a["A"], b["B"])
        self.assertEqual(a["B"], b["A"])
        self.assertNotIn("personal_confirmation", json.dumps(a))
        self.assertNotIn('"hint"', json.dumps(a))
        self.assertIsNone(REFERENCE.search(json.dumps(a)))
        self.assertIn("Original title", json.dumps(a))

    def test_url_removal_explicit_coverage_and_conservative_budget(self):
        records = {
            "x": record("head https://example.test/123-1234567-1234567 " + "body " * 4000),
            "y": record(),
        }
        state = state_for(
            {"documents": ["x", "y"], "relation": "same_order", "mode": "original"}, records, "AB"
        )
        self.assertNotIn("https://", json.dumps(state))
        self.assertFalse(state["A"]["coverage"]["complete_retained_view"])
        self.assertIn("source excerpt omitted", state["A"]["source_evidence"])
        for instructions in QUESTIONS.values():
            self.assertLessEqual(
                len((json.dumps(state, ensure_ascii=False) + instructions).encode()), 7000
            )

    def test_removes_urls_after_real_newlines_and_inside_saved_fields(self):
        value = record("First line\nhttps://example.test/private\nLast line")
        value["observations"][0]["items"][0]["name"] = "https://example.test/item"
        state = state_for(
            {"documents": ["x", "y"], "relation": "same_order", "mode": "original"},
            {"x": value, "y": record()},
            "AB",
        )
        self.assertNotIn("https://", json.dumps(state))
        self.assertIn("First line", state["A"]["source_evidence"])
        self.assertIn("Last line", state["A"]["source_evidence"])

    def test_native_scores_need_valid_numbers_and_bounded_usage(self):
        self.assertEqual(
            score({"answers": {"same": {"noul": 0.75}}, "usage": {"input_tokens": 100}}, "same"),
            0.75,
        )
        for value in [True, None, float("nan"), -1, 2]:
            with self.assertRaises(ValueError):
                score(
                    {"answers": {"same": {"noul": value}}, "usage": {"input_tokens": 100}}, "same"
                )
        with self.assertRaises(ValueError):
            score({"answers": {"same": {"noul": 0.7}}, "usage": {"input_tokens": 8192}}, "same")

    def test_review_tags_abstain_on_incompleteness_conflict_and_order_effects(self):
        same = {"same": 0.95, "different": 0.02, "sufficient": 0.96}
        different = {"same": 0.02, "different": 0.95, "sufficient": 0.96}
        self.assertEqual(review_tag([same, same]), "Possible match — review")
        self.assertEqual(review_tag([different, different]), "Likely different — review")
        self.assertEqual(review_tag([same]), "Incomplete assessment")
        self.assertEqual(review_tag([same, different]), "Order-sensitive — review")
        conflict = {**same, "different": 0.95}
        self.assertEqual(review_tag([conflict, conflict]), "Conflicting judgments — review")
        insufficient = {**same, "sufficient": 0.5}
        self.assertEqual(review_tag([insufficient, insufficient]), "More evidence needed")


if __name__ == "__main__":
    unittest.main()
