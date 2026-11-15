"""Frozen Laya selection protocol: calibration-only mean raw binary log loss.

Declared to coordinator before running either full Laya representation. Test
summaries are not inputs. Ties retain native noul. No production model selection.
"""

import argparse
import hashlib
import json
from pathlib import Path

from core import LABELS, label_metrics


def select(runs):
    cal = {
        name: [row for row in rows if row["split"] == "calibration"] for name, rows in runs.items()
    }
    if set(cal) != {"noul", "choice"}:
        raise ValueError("Exactly native noul and neutral A/B choice required")
    ids = [{r["id"] for r in rows} for rows in cal.values()]
    scored_ids = [
        {r["id"] for r in rows if r["prediction"]["status"] == "ok"} for rows in cal.values()
    ]
    if ids[0] != ids[1] or scored_ids[0] != scored_ids[1]:
        raise ValueError("Calibration ID coverage differs; no automatic representation selection")
    losses = {}
    for name, rows in cal.items():
        per_label = {}
        for label in LABELS:
            classes = {
                r["labels"][label]
                for r in rows
                if r["prediction"]["status"] == "ok" and r["labels"][label] is not None
            }
            metrics = label_metrics(rows, label)
            if classes != {True, False} or metrics["scored_support"] < 10:
                raise ValueError("Insufficient calibration support; no representation selection")
            per_label[label] = metrics["log_loss"]
        losses[name] = {
            "per_label_log_loss": per_label,
            "mean_raw_log_loss": sum(per_label.values()) / len(LABELS),
        }
    chosen = (
        "choice"
        if losses["choice"]["mean_raw_log_loss"] < losses["noul"]["mean_raw_log_loss"]
        else "noul"
    )
    return {
        "criterion": (
            "Lowest unweighted mean raw binary log loss across four calibration labels; "
            "equal successful ID coverage; ties retain noul"
        ),
        "chosen_representation": chosen,
        "calibration_ids": sorted(ids[0]),
        "scored_calibration_ids": sorted(scored_ids[0]),
        "losses": losses,
        "selection_uses_test_labels": False,
        "warning": (
            "Provisional synthetic representation choice only; no production model acceptance"
        ),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--noul", type=Path, required=True)
    p.add_argument("--choice", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    runs = {
        name: [json.loads(line) for line in path.read_text().splitlines()]
        for name, path in [("noul", args.noul), ("choice", args.choice)]
    }
    result = select(runs)
    result["protocol_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(args.out)
