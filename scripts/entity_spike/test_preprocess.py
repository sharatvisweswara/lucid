import unittest

from preprocess import View, bounded_view, source_span, without_urls


class Views(unittest.TestCase):
    def test_markdown_label_and_tracking_fragment(self):
        original = "Amazon: [View your order](https://u001.example.test/click?id=3). Delivered."
        view = without_urls(bounded_view(original))
        self.assertEqual(view.text, "Amazon: View your order. Delivered.")
        self.assertNotIn("u001", view.text)
        self.assertEqual(original[slice(*source_span(view, "View your order"))], "View your order")

    def test_raw_url_and_sentence_punctuation(self):
        view = without_urls(bounded_view("Read https://u001.example.test/x. Then continue."))
        self.assertEqual(view.text, "Read . Then continue.")

    def test_parentheses_inside_markdown_destination(self):
        view = without_urls(bounded_view("[Article](https://example.test/A_(B)) next"))
        self.assertEqual(view.text, "Article next")

    def test_relative_link(self):
        self.assertEqual(without_urls(bounded_view("[Help](/help?q=1)")).text, "Help")

    def test_reference_link(self):
        view = without_urls(bounded_view("[Order][x]\n[x]: https://u001.example.test/x\n"))
        self.assertEqual(view.text, "Order\n\n")

    def test_autolink(self):
        self.assertEqual(
            without_urls(bounded_view("See <https://u001.example.test/x> now")).text, "See  now"
        )

    def test_html_link_text(self):
        self.assertEqual(
            without_urls(bounded_view('<a href="https://u001.example.test">Order</a>')).text,
            "Order",
        )

    def test_email_and_named_digit_brand_unchanged(self):
        text = "Contact Alex at alex@example.test about 3M and Windows 11."
        self.assertEqual(without_urls(bounded_view(text)).text, text)

    def test_angle_email_addresses_and_message_ids_are_not_html(self):
        text = 'From: "Amazon" <orders@example.test>; id <ABC.123@example.test>'
        self.assertEqual(without_urls(bounded_view(text)).text, text)

    def test_url_fragment_at_excerpt_boundary_is_still_removed(self):
        text = "Before https://example.test/" + "u001" * 10000 + " End"
        view = bounded_view(text, 1000)
        clean = without_urls(view, text)
        self.assertNotIn("u001", clean.text)
        self.assertIn("End", clean.text)

    def test_bounded_unicode_source_and_mapping(self):
        text = "A" * 10000 + "測試" * 10000 + "Z" * 10000
        view = bounded_view(text)
        self.assertLessEqual(len(view.text.encode()), 16000)
        self.assertFalse(view.complete)
        self.assertIn("source excerpt omitted", view.text)
        self.assertEqual(text[slice(*source_span(view, "ZZZZ"))], "ZZZZ")
        self.assertIsNone(source_span(view, "source excerpt omitted"))

    def test_no_fabricated_joined_evidence(self):
        view = View("Amazon", (0, 1, 2, 30, 31, 32), 33, False)
        self.assertIsNone(source_span(view, "Amazon"))

    def test_original_immutable_and_deterministic(self):
        original = bounded_view("[Amazon](https://u001.example.test) order")
        self.assertEqual(without_urls(original), without_urls(original))
        self.assertIn("u001", original.text)


if __name__ == "__main__":
    unittest.main()
