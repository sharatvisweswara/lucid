"Self-contained tests. unittest only; no repository conftest or database access."

import json
import math
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from adapters import OllamaBaseline, question_schema, snapshot
from core import (
    LABELS,
    ROOT,
    Prediction,
    excerpt,
    fit_temperatures,
    label_metrics,
    load_fixtures,
    policy,
    policy_metrics,
    rule_decision,
    temperature,
)
from make_fixtures import build
from select_representation import select


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.rows = load_fixtures(ROOT / "fixtures/screening.jsonl")

    def result(self, row, status="ok", score=0.5):
        return {
            **row,
            "prediction": asdict(
                Prediction(status, dict.fromkeys(LABELS, score) if status == "ok" else {})
            ),
            "rule_decision": rule_decision(row),
        }

    def test_grouped_nonoverlapping_provisional_fixture_set(self):
        self.assertTrue(100 <= len(self.rows) <= 200)
        cal = {r["family"] for r in self.rows if r["split"] == "calibration"}
        test = {r["family"] for r in self.rows if r["split"] == "test"}
        self.assertFalse(cal & test)
        self.assertTrue(all(not r["provenance"]["human_reviewed"] for r in self.rows))
        for split in ("calibration", "test"):
            for label in LABELS:
                self.assertEqual(
                    {r["labels"][label] for r in self.rows if r["split"] == split},
                    {True, False, None},
                )
        self.assertTrue(any(sum(v is True for v in r["labels"].values()) == 4 for r in self.rows))

    def test_fixture_artifact_matches_reproducible_authoring_source(self):
        self.assertEqual(self.rows, build())

    def test_domain_rules_preserve_precedence(self):
        row = {
            **self.rows[0],
            "config": {
                "deny_domains": ["example.invalid"],
                "allow_senders": [self.rows[0]["sender"]],
            },
        }
        self.assertEqual(rule_decision(row)["rule"], "deny_domain")
        row["config"] = {"allow_domains": ["example.invalid"]}
        row["headers"] = {"Precedence": "bulk"}
        self.assertEqual(rule_decision(row)["rule"], "allow_domain")

    def test_fixture_loader_rejects_family_leak(self):
        a, b = self.rows[:2]
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "bad.jsonl"
            p.write_text(json.dumps(a) + "\n" + json.dumps({**b, "split": "test"}))
            with self.assertRaisesRegex(ValueError, "family leaks"):
                load_fixtures(p)

    def test_unknown_is_not_four_negative(self):
        row = self.result(self.rows[0], "unavailable")
        self.assertEqual(policy(row), "review")
        m = label_metrics([row], "promotional")
        self.assertEqual(m["scored_support"], 0)
        self.assertEqual(m["coverage"], 0)
        self.assertIsNone(m["brier"])
        self.assertIsNone(m["recall_on_decided"])

    def test_null_targets_excluded_from_proper_scoring(self):
        row = self.result({**self.rows[0], "labels": dict.fromkeys(LABELS, None)})
        m = label_metrics([row], "urgent")
        self.assertEqual(m["unknown_target"], 1)
        self.assertEqual(m["known_support"], 0)
        self.assertIsNone(m["brier"])

    def test_metrics_known_numeric_example(self):
        rows = [self.result(self.rows[0], score=0.75), self.result(self.rows[1], score=0.25)]
        rows[0]["labels"] = dict.fromkeys(LABELS, True)
        rows[1]["labels"] = dict.fromkeys(LABELS, False)
        m = label_metrics(rows, "urgent")
        self.assertEqual((m["tp"], m["fp"], m["fn"], m["tn"]), (1, 0, 0, 1))
        self.assertAlmostEqual(m["brier"], 0.0625)
        self.assertAlmostEqual(m["log_loss"], -math.log(0.75))

    def test_unavailability_not_hidden_by_conditional_recall(self):
        positive = {**self.rows[0], "labels": dict.fromkeys(LABELS, True)}
        m = label_metrics(
            [self.result(positive, score=0.9), self.result(positive, status="unknown")], "urgent"
        )
        self.assertEqual(m["recall_on_decided"], 1.0)
        self.assertEqual(m["positive_capture_including_abstentions"], 0.5)

    def test_calibration_cannot_read_test_labels(self):
        cal = [self.result(r, score=0.8 if i % 2 else 0.2) for i, r in enumerate(self.rows)]
        before = fit_temperatures(cal)
        changed = [
            {**r, "labels": dict.fromkeys(LABELS, True)} if r["split"] == "test" else r
            for r in cal
        ]
        self.assertEqual(before, fit_temperatures(changed))

    def test_calibration_requires_both_classes(self):
        row = self.result(
            {**self.rows[0], "split": "calibration", "labels": dict.fromkeys(LABELS, True)}
        )
        self.assertFalse(fit_temperatures([row] * 20)["urgent"]["fitted"])

    def test_deny_then_allow_then_bulk_precedence_from_current_source(self):
        def by_tag(tag):
            return next(r for r in self.rows if tag in r["tags"])

        self.assertEqual(rule_decision(by_tag("rule-deny"))["rule"], "deny_sender")
        self.assertEqual(rule_decision(by_tag("rule-allow"))["rule"], "allow_sender")
        self.assertEqual(rule_decision(by_tag("rule-bulk"))["rule"], "bulk_header:precedence_bulk")
        self.assertIsNone(rule_decision(by_tag("rule-bulk-disabled")))
        self.assertEqual(policy(self.result(by_tag("rule-deny"), "unavailable")), "rejected")

    def test_rule_quarantine_included_in_useful_risk(self):
        row = next(r for r in self.rows if "rule-bulk" in r["tags"])
        m = policy_metrics([self.result(row)])
        self.assertEqual(m["false_quarantine"], 1)
        self.assertEqual(m["rule_decisions"], 1)

    def test_source_capture_disable_bypasses_classifier(self):
        row = {**self.rows[0], "config": {"run_classifier": False}}
        self.assertEqual(policy(self.result(row, "error")), "indexed")

    def test_schema_is_four_binary_decisions(self):
        for style in ("noul", "choice"):
            normal = question_schema(style)
            reverse = question_schema(style, True)
            self.assertEqual(set(normal), set(LABELS))
            if style == "choice":
                self.assertEqual(normal["urgent"]["criteria"], reverse["urgent"]["criteria"])
                self.assertNotEqual(
                    list(normal["urgent"]["criteria"]), list(reverse["urgent"]["criteria"])
                )

    def test_invalid_native_numbers_fail_closed(self):
        for bad in (float("nan"), float("inf"), -1, 2, True):
            with self.assertRaises(ValueError):
                Prediction("ok", dict.fromkeys(LABELS, bad)).validate()
        with self.assertRaises(ValueError):
            Prediction("ok", {"urgent": 0.5}).validate()

    def test_excerpt_records_omitted_evidence(self):
        row = next(r for r in self.rows if "long" in r["tags"])
        text, coverage = excerpt(row)
        self.assertTrue(coverage["body_truncated"])
        self.assertEqual(coverage["body_chars_sent"], 2000)
        self.assertNotIn("Current instruction: reply immediately", text)

    def test_cloud_endpoint_and_credentials_forbidden(self):
        for url in (
            "https://api.openai.com",
            "http://example.com",
            "http://localhost:11434",
            "http://secret@127.0.0.1:11434",
            "http://127.0.0.1:11434?key=secret",
        ):
            with self.assertRaises(ValueError):
                OllamaBaseline(url, "local")

    def test_missing_pinned_checkpoint_is_explicit(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            self.assertRaisesRegex(FileNotFoundError, "run provision.py explicitly"),
        ):
            snapshot("laya", Path(directory))

    def test_constant_scores_finite_log_loss(self):
        for value in (0.0, 1.0):
            for fitted_temperature in (0.25, 1.0, 8.0):
                self.assertTrue(0 < temperature(value, fitted_temperature) < 1)
        rows = [self.result(row, score=float(index % 2)) for index, row in enumerate(self.rows)]
        self.assertTrue(
            all(math.isfinite(result["temperature"]) for result in fit_temperatures(rows).values())
        )

    def test_representation_selection_ignores_held_out_labels(self):
        native = [self.result(row, score=0.5) for row in self.rows]
        alternate = [self.result(row, score=0.6) for row in self.rows]
        before = select({"noul": native, "choice": alternate})
        modified = [
            {**row, "labels": dict.fromkeys(LABELS, True)} if row["split"] == "test" else row
            for row in alternate
        ]
        self.assertEqual(before, select({"noul": native, "choice": modified}))

    def test_representation_selection_rejects_unequal_coverage(self):
        native = [self.result(row) for row in self.rows]
        alternate = [self.result(row) for row in self.rows]
        alternate[0]["prediction"] = asdict(Prediction("unavailable"))
        with self.assertRaisesRegex(ValueError, "coverage differs"):
            select({"noul": native, "choice": alternate})


if __name__ == "__main__":
    unittest.main()
