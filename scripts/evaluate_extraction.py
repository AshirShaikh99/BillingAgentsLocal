"""Evaluate genuine PDF/OCR extraction against versioned human-reviewed gold records."""

import argparse
import json
import tempfile
import time
from pathlib import Path

from invoice_workspace.config import Settings
from invoice_workspace.engine import process_one
from invoice_workspace.inference import ModelService
from invoice_workspace.store import Store
from invoice_workspace.workflow import Workflow

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--output", default="benchmarks/results/extraction.json")
    args = parser.parse_args()
    manifest = Path(args.manifest)
    entries = json.loads(manifest.read_text())
    settings = Settings.load(args.config)
    rows = []
    for entry in entries:
        with tempfile.TemporaryDirectory() as root:
            store = Store(root)
            service = ModelService(settings)
            workflow = Workflow(store, settings, service)
            pdf = manifest.parent / entry["pdf"]
            gold = json.loads((manifest.parent / entry["golden"]).read_text())
            store.enqueue(pdf.name, pdf.read_bytes())
            start = time.perf_counter()
            process_one(store, workflow, settings)
            seconds = time.perf_counter() - start
            document = store.documents()[0]
            actual = document["data"] or {}
            checks = {k: actual.get(k) == v for k, v in gold.items()}
            rows.append(
                {
                    "pdf": entry["pdf"],
                    "seconds": seconds,
                    "state": document["state"],
                    "error": document["error"],
                    "checks": checks,
                    "correct_fields": sum(checks.values()),
                    "total_fields": len(checks),
                    "metadata": document["metadata"],
                }
            )
            workflow.close()
            service.close()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "mode": "actual_pdf_extraction",
                "config": settings.model_dump(mode="json"),
                "results": rows,
            },
            indent=2,
        )
    )
    print(output)
