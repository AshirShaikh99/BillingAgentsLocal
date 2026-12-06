"""Explicit promotion gate. Never called by training, ingestion, or the watcher."""

import argparse
import json
import math
from hashlib import sha256
from pathlib import Path

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--evaluation", required=True)
    p.add_argument("--acknowledge-error-review", action="store_true")
    p.add_argument("--min-precision", type=float, default=0.98)
    p.add_argument("--min-recall", type=float, default=0.90)
    p.add_argument("--min-pairs", type=int, default=100)
    p.add_argument("--output", default="models/promoted.json")
    args = p.parse_args()
    evaluation = json.loads(Path(args.evaluation).read_text())
    model = Path(args.model)
    if not args.acknowledge_error_review:
        raise SystemExit(
            "Promotion requires explicit human error-review acknowledgement"
        )
    if evaluation["model_sha256"] != sha256(model.read_bytes()).hexdigest():
        raise SystemExit("Evaluation does not belong to this artifact")
    if evaluation.get("leakage_protection_complete") is not True:
        raise SystemExit(
            "Promotion requires evaluation with complete training-group isolation metadata; retrain legacy artifacts first"
        )
    values = [
        args.min_precision,
        args.min_recall,
        evaluation["model"]["precision"],
        evaluation["model"]["recall"],
    ]
    if args.min_pairs < 1 or any(
        not math.isfinite(value) or not 0 <= value <= 1 for value in values
    ):
        raise SystemExit(
            "Precision/recall thresholds and scores must be finite values between 0 and 1; minimum pairs must be positive"
        )
    if (
        evaluation["pairs"] < args.min_pairs
        or evaluation["model"]["precision"] < args.min_precision
        or evaluation["model"]["recall"] < args.min_recall
    ):
        raise SystemExit("Model does not meet the explicit promotion thresholds")
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {
                "model": str(model.resolve()),
                "evaluation": str(Path(args.evaluation).resolve()),
                "human_error_review_acknowledged": True,
                "automatic_activation": False,
            },
            indent=2,
        )
    )
    print(target)
