import unittest

from analyze import evaluate_entity, strict_json
from preprocess import bounded_view, without_urls

PROTOCOL = {"types": ["organization", "person", "product"], "roles": ["merchant", "named_subject"]}


class Validation(unittest.TestCase):
    def test_url_occurrence_is_not_entity_support(self):
        text = "View https://u001.example.test/order"
        item = {
            "name": "u001",
            "type": "organization",
            "role": None,
            "evidence": "https://u001.example.test/order",
        }
        result = evaluate_entity(item, bounded_view(text), text, PROTOCOL)
        self.assertIn("all_name_occurrences_inside_urls", result["issues"])

    def test_valid_mention_maps_original(self):
        text = "[Amazon](https://u001.example.test) confirmed the order."
        item = {
            "name": "Amazon",
            "type": "organization",
            "role": "merchant",
            "evidence": "Amazon confirmed the order.",
        }
        result = evaluate_entity(item, without_urls(bounded_view(text)), text, PROTOCOL)
        # URL-free quotes can map to multiple actual original spans; never invent one span.
        self.assertEqual(result["status"], "grounded_occurrence")
        self.assertIsNone(result["original_quote_span"])
        self.assertTrue(result["quote_transformed_by_removals"])
        self.assertEqual(
            "".join(text[start:end] for start, end in result["original_quote_segments"]),
            item["evidence"],
        )
        self.assertEqual(result["original_span"], [1, 7])

    def test_correct_plain_grounding_is_not_adjudicated_truth(self):
        text = "Amazon confirmed the order."
        item = {"name": "Amazon", "type": "organization", "role": "merchant", "evidence": text}
        result = evaluate_entity(item, bounded_view(text), text, PROTOCOL)
        self.assertEqual(result["status"], "grounded_occurrence")
        self.assertEqual(result["semantic_accuracy"], "not_adjudicated")

    def test_no_string_coercion_for_null_or_numbers(self):
        for name in [None, 123]:
            item = {"name": name, "type": "person", "role": None, "evidence": "Alex"}
            self.assertIn(
                "invalid_name",
                evaluate_entity(item, bounded_view("Alex"), "Alex", PROTOCOL)["issues"],
            )

    def test_duplicate_keys_rejected(self):
        with self.assertRaises(ValueError):
            strict_json('{"entities":[],"entities":[]}')

    def test_unknown_type_and_role(self):
        item = {"name": "Amazon", "type": "bank", "role": "payer", "evidence": "Amazon"}
        result = evaluate_entity(item, bounded_view("Amazon"), "Amazon", PROTOCOL)
        self.assertIn("invalid_type", result["issues"])
        self.assertIn("invalid_role", result["issues"])


if __name__ == "__main__":
    unittest.main()
