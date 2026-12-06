"""Combine explicit reviewed labels; reject contradictions, never infer labels."""

import argparse
import csv
from pathlib import Path

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    combined = {}
    columns = ["supplier", "invoice_description", "order_description", "label"]
    for filename in args.inputs:
        with open(filename, encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not {
                "supplier",
                "invoice_description",
                "order_description",
                "label",
            }.issubset(reader.fieldnames or []):
                raise ValueError("Missing required reviewed-label fields")
            for field in reader.fieldnames or []:
                if field not in columns:
                    columns.append(field)
            for row in reader:
                if row["label"] not in {"0", "1"}:
                    raise ValueError("Labels must be 0 or 1")
                key = tuple(
                    " ".join(row[k].lower().split())
                    for k in ["supplier", "invoice_description", "order_description"]
                )
                if key in combined and combined[key]["label"] != row["label"]:
                    raise ValueError(
                        "Conflicting reviewed labels; adjudicate them before training"
                    )
                combined[key] = row
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(combined.values())
    print(f"{len(combined)} reviewed pairs written to {target}")
