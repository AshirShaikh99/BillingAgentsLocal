import argparse
import json

from invoice_workspace.matching import train

if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="Train a line matcher with supplier-held-out evaluation"
    )
    p.add_argument("--data", default="datasets/v1/matches.csv")
    p.add_argument("--output", default="models/matcher.joblib")
    args = p.parse_args()
    print(json.dumps(train(args.data, args.output), indent=2))
