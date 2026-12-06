"""Separate optional voice evaluation; manifest contains human-transcribed WAV references."""

import argparse
import json
import time
from pathlib import Path

from invoice_workspace.voice import transcribe


def distance(a, b):
    prior = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(current[-1] + 1, prior[j] + 1, prior[j - 1] + (x != y)))
        prior = current
    return prior[-1]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--output", default="benchmarks/results/voice.json")
    args = p.parse_args()
    manifest = Path(args.manifest)
    rows = []
    for entry in json.loads(manifest.read_text()):
        start = time.perf_counter()
        result = transcribe((manifest.parent / entry["wav"]).read_bytes(), args.model)
        reference = entry["text"].lower().split()
        hypothesis = result["text"].lower().split()
        rows.append(
            {
                "wav": entry["wav"],
                "reference": entry["text"],
                "transcript": result["text"],
                "word_errors": distance(reference, hypothesis),
                "reference_words": len(reference),
                "seconds": time.perf_counter() - start,
            }
        )
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {
                "model": args.model,
                "word_error_rate": sum(r["word_errors"] for r in rows)
                / max(1, sum(r["reference_words"] for r in rows)),
                "results": rows,
            },
            indent=2,
        )
    )
    print(target)
