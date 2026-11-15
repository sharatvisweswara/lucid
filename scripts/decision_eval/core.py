"Evaluation contracts and metrics; stdlib only, no application imports or DB."

import ast
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
LABELS = ("promotional", "urgent", "needs_reply", "informational")
RUBRIC_VERSION = "screen-v1"
QUESTIONS = {
    "promotional": (
        "Does this email contain marketing, sales, newsletters, cold outreach, or advertisements?"
    ),
    "urgent": (
        "Does the recipient need to address a real current time-sensitive "
        "issue immediately? A sales deadline alone is not urgent."
    ),
    "needs_reply": (
        "Does this email currently expect a response from the recipient? "
        "Quoted or withdrawn requests do not count."
    ),
    "informational": (
        "Does this email provide status updates, notifications, or factual "
        "information for the recipient?"
    ),
}


def load_fixtures(path):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    ids, bodies, families = set(), set(), {}
    for r in rows:
        if r["id"] in ids:
            raise ValueError("duplicate fixture ID")
        ids.add(r["id"])
        if r["split"] not in ("calibration", "test"):
            raise ValueError("invalid split")
        if families.setdefault(r["family"], r["split"]) != r["split"]:
            raise ValueError("scenario family leaks across calibration/test")
        fingerprint = hashlib.sha256(
            json.dumps([r["subject"], r["sender"], r["body"]]).encode()
        ).hexdigest()
        if fingerprint in bodies:
            raise ValueError("duplicate fixture content")
        bodies.add(fingerprint)
        if set(r["labels"]) != set(LABELS):
            raise ValueError("must contain four independent judgments")
        if any(value is not None and type(value) is not bool for value in r["labels"].values()):
            raise ValueError("labels must be boolean or null, never missing-as-negative")
        if r["useful"] is not None and type(r["useful"]) is not bool:
            raise ValueError("invalid useful label")
        if r["provenance"]["human_reviewed"]:
            raise ValueError("this screening set must not claim reviewed gold")
    return rows


@dataclass
class Prediction:
    status: str
    scores: dict = field(default_factory=dict)
    semantics: str = "unavailable"
    error: str | None = None
    native: dict = field(default_factory=dict)

    def validate(self):
        if self.status not in ("ok", "unknown", "unavailable", "error"):
            raise ValueError("invalid prediction status")
        if self.status == "ok" and set(self.scores) != set(LABELS):
            raise ValueError("successful prediction must score all four labels")
        for p in self.scores.values():
            if type(p) not in (int, float) or not math.isfinite(p) or not 0 <= p <= 1:
                raise ValueError("invalid bounded score")
        return self


def current_baseline_source():
    """Extract only the current pure triage helpers/prompt using AST, avoiding config/DB.

    This follows the checkout's actual baseline, and records its source hash.
    Never execute imports, module initialization, model clients, or repository tests.
    """
    path = ROOT.parents[1] / "src/hermione/ingest/streams/triage.py"
    source = path.read_text()
    tree = ast.parse(source)
    names = {
        "_extract_email_address",
        "_sender_domain",
        "_check_deny",
        "_check_allow",
        "_detect_bulk_header",
        "_clean_classifier_json",
    }
    nodes = [
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    prompt = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "_CLASSIFY_PROMPT" for t in node.targets)
    )
    module = ast.Module(
        body=[
            ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0),
            *nodes,
        ],
        type_ignores=[],
    )
    ast.fix_missing_locations(module)
    namespace = {"re": re, "_EMAIL_RE": re.compile(r"<([^>]+)>")}
    exec(compile(module, str(path), "exec"), namespace)
    return namespace, prompt, hashlib.sha256(source.encode()).hexdigest()


def rule_decision(row):
    helpers, _, _ = current_baseline_source()
    address = helpers["_extract_email_address"](row["sender"])
    domain = helpers["_sender_domain"](address)
    defaults = dict(
        deny_senders=[],
        deny_domains=[],
        allow_senders=[],
        allow_domains=[],
        drop_bulk=True,
        run_classifier=True,
    )
    cfg = SimpleNamespace(**(defaults | row.get("config", {})))
    deny = helpers["_check_deny"](address, domain, cfg)
    if deny:
        return {"disposition": "rejected", "rule": deny}
    allow = helpers["_check_allow"](address, domain, cfg)
    if allow:
        return {"disposition": "indexed", "rule": allow}
    msg = EmailMessage()
    for name, value in row.get("headers", {}).items():
        msg[name] = value
    bulk = helpers["_detect_bulk_header"](msg) if cfg.drop_bulk else None
    if bulk:
        return {"disposition": "quarantined", "rule": bulk}
    if not cfg.run_classifier:
        return {"disposition": "indexed", "rule": "no_classifier"}
    return None


def excerpt(row, max_chars=2000):
    body = row["body"][:max_chars]
    return (
        f"From: {row['sender']}\nSubject: {row['subject']}\n\n{body}",
        {
            "body_chars_total": len(row["body"]),
            "body_chars_sent": len(body),
            "body_truncated": len(body) < len(row["body"]),
            "coverage_meaning": (
                "characters of body supplied; native token coverage reported separately"
            ),
        },
    )


def temperature(p, value):
    p = min(1 - 1e-7, max(1e-7, p))
    x = math.log(p / (1 - p)) / value
    # Small temperatures can round sigmoid to exactly 1 even after input clipping.
    # Keep proper scoring finite for deterministic 0/1 indicators too.
    return min(1 - 1e-12, max(1e-12, 1 / (1 + math.exp(-x))))


def fit_temperatures(rows):
    result = {}
    for label in LABELS:
        pairs = [
            (r["prediction"]["scores"][label], r["labels"][label])
            for r in rows
            if r["split"] == "calibration"
            and r["prediction"]["status"] == "ok"
            and r["labels"][label] is not None
        ]
        if len(pairs) < 10 or len({y for _, y in pairs}) < 2:
            result[label] = {"temperature": 1.0, "n": len(pairs), "fitted": False}
            continue
        grid = [0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0]

        def loss(t, pairs=pairs):
            return sum(
                -(math.log(temperature(p, t)) if y else math.log(1 - temperature(p, t)))
                for p, y in pairs
            ) / len(pairs)

        best = min(grid, key=loss)
        result[label] = {
            "temperature": best,
            "n": len(pairs),
            "fitted": True,
            "calibration_log_loss": loss(best),
        }
    return result


def percentile(values, q):
    if not values:
        return None
    v = sorted(values)
    x = (len(v) - 1) * q
    lo = int(x)
    hi = min(len(v) - 1, lo + 1)
    return v[lo] * (hi - x) + v[hi] * (x - lo) if lo != hi else v[lo]


def label_metrics(rows, label, t=1.0, cutoff=0.5, abstain_margin=0.0):
    known = [r for r in rows if r["labels"][label] is not None]
    pairs = [
        (temperature(r["prediction"]["scores"][label], t), r["labels"][label])
        for r in known
        if r["prediction"]["status"] == "ok"
    ]
    decided = [(p, y) for p, y in pairs if abs(p - 0.5) >= abstain_margin]
    tp = sum(p >= cutoff and y for p, y in decided)
    fp = sum(p >= cutoff and not y for p, y in decided)
    fn = sum(p < cutoff and y for p, y in decided)
    tn = sum(p < cutoff and not y for p, y in decided)
    bins = []
    for i in range(10):
        b = [(p, y) for p, y in pairs if i / 10 <= p < (i + 1) / 10]
        if b:
            bins.append(
                {
                    "lower": i / 10,
                    "n": len(b),
                    "mean_score": sum(p for p, _ in b) / len(b),
                    "positive_fraction": sum(y for _, y in b) / len(b),
                }
            )
    return {
        "known_support": len(known),
        "unknown_target": len(rows) - len(known),
        "scored_support": len(pairs),
        "decided_support": len(decided),
        "coverage": len(decided) / len(known) if known else None,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall_on_decided": tp / (tp + fn) if tp + fn else None,
        "positive_capture_including_abstentions": tp / sum(bool(r["labels"][label]) for r in known)
        if any(r["labels"][label] for r in known)
        else None,
        "brier": sum((p - y) ** 2 for p, y in pairs) / len(pairs) if pairs else None,
        "log_loss": sum(-(math.log(p) if y else math.log(1 - p)) for p, y in pairs) / len(pairs)
        if pairs
        else None,
        "ece_10_bins": sum(b["n"] * abs(b["mean_score"] - b["positive_fraction"]) for b in bins)
        / len(pairs)
        if pairs
        else None,
        "reliability_bins": bins,
    }


def policy(row, threshold=0.6, promo_temperature=1.0):
    rule = row.get("rule_decision")
    if rule:
        return rule["disposition"]
    pred = row["prediction"]
    if pred["status"] != "ok":
        return "review"
    return (
        "quarantined"
        if temperature(pred["scores"]["promotional"], promo_temperature) >= threshold
        else "indexed"
    )


def policy_metrics(rows, threshold=0.6, promo_temperature=1.0):
    useful = [r for r in rows if r["useful"] is True]
    false_quarantine = sum(
        policy(r, threshold, promo_temperature) == "quarantined" for r in useful
    )
    # Report rejection separately; deny rules must remain authoritative.
    return {
        "useful_support": len(useful),
        "false_quarantine": false_quarantine,
        "false_quarantine_ids": [
            r["id"] for r in useful if policy(r, threshold, promo_temperature) == "quarantined"
        ],
        "false_quarantine_rate": false_quarantine / len(useful) if useful else None,
        "useful_rejected_by_rules": sum(
            policy(r, threshold, promo_temperature) == "rejected" for r in useful
        ),
        "review": sum(policy(r, threshold, promo_temperature) == "review" for r in rows),
        "rule_decisions": sum(r.get("rule_decision") is not None for r in rows),
        "threshold": threshold,
    }


def summarize(rows, calibration):
    test = [r for r in rows if r["split"] == "test"]
    ok = [r for r in test if r["prediction"]["status"] == "ok"]
    errors = []
    for row in test:
        pred = row["prediction"]
        wrong = [
            label
            for label in LABELS
            if row["labels"][label] is not None
            and pred["status"] == "ok"
            and (pred["scores"][label] >= 0.5) != row["labels"][label]
        ]
        if wrong or pred["status"] != "ok":
            errors.append(
                {
                    "id": row["id"],
                    "tags": row["tags"],
                    "status": pred["status"],
                    "error": pred.get("error"),
                    "wrong_labels_at_0.5": wrong,
                }
            )
    warm = [
        r["latency_ms"]
        for r in rows
        if r.get("phase") == "warm" and r["prediction"]["status"] == "ok"
    ]
    return {
        "warning": (
            "PROVISIONAL SYNTHETIC SCREENING; NOT HUMAN GOLD; paired paraphrases "
            "are dependent; no production acceptance claim"
        ),
        "test_messages": len(test),
        "overall_messages": len(rows),
        "overall_status_counts": {
            status: sum(r["prediction"]["status"] == status for r in rows)
            for status in ("ok", "unknown", "unavailable", "error")
        },
        "test_families": len({r["family"] for r in test}),
        "status_counts": {
            s: sum(r["prediction"]["status"] == s for r in test)
            for s in ("ok", "unknown", "unavailable", "error")
        },
        "coverage_all_test": len(ok) / len(test) if test else None,
        "raw": {label: label_metrics(test, label) for label in LABELS},
        "calibrated": {
            label: label_metrics(test, label, calibration[label]["temperature"])
            for label in LABELS
        },
        "coverage_at_abstain_margin_0.1": {
            label: label_metrics(
                test, label, calibration[label]["temperature"], abstain_margin=0.1
            )
            for label in LABELS
        },
        "current_label_cutoffs": {
            label: label_metrics(test, label, cutoff=0.3 if label == "promotional" else 0.5)
            for label in LABELS
        },
        "policy_current_0.6": policy_metrics(test),
        "latency_ms": {
            "warm_n": len(warm),
            "warm_p50": percentile(warm, 0.5),
            "warm_p95": percentile(warm, 0.95),
            "first_request": next(
                (r["latency_ms"] for r in rows if r.get("phase") == "first_request"), None
            ),
        },
        "errors": errors,
    }
