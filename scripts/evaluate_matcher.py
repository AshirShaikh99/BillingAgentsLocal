import argparse
import json
from pathlib import Path

from invoice_workspace.matching import evaluate

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--output", default="benchmarks/results/matcher-evaluation.json")
    args = p.parse_args()
    result = evaluate(args.data, args.model)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
