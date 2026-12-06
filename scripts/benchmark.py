"""Run versioned cases through real persisted workflows and report measured limits."""

import argparse
import importlib.metadata
import json
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

from invoice_workspace.config import Settings
from invoice_workspace.engine import process_case, process_one
from invoice_workspace.inference import ModelService
from invoice_workspace.store import Store
from invoice_workspace.workflow import Workflow

try:
    import resource
except ImportError:
    resource = None  # Windows has no standard-library process RSS counter.


def run(dataset, settings, repeats):
    fixtures = json.loads(Path(dataset).read_text())
    results = []
    for _ in range(repeats):
        for fixture in fixtures["cases"]:
            with tempfile.TemporaryDirectory() as directory:
                store = Store(directory)
                service = ModelService(settings)
                workflow = Workflow(store, settings, service)
                start = time.perf_counter()
                for doc in fixture["documents"]:
                    if "file" in doc:
                        path = Path(dataset).parent / doc["file"]
                        store.enqueue(path.name, path.read_bytes())
                    else:
                        store.enqueue(doc["number"] + ".json", json.dumps(doc).encode())
                deadline = time.monotonic() + settings.job_timeout * 3
                while time.monotonic() < deadline:
                    if process_one(store, workflow, settings):
                        continue
                    if process_case(store, workflow, settings):
                        continue
                    with store.db() as db:
                        queued = db.execute(
                            "SELECT COUNT(*) FROM (SELECT id FROM jobs WHERE state='queued' UNION ALL SELECT id FROM case_jobs WHERE state='queued')"
                        ).fetchone()[0]
                    if not queued:
                        break
                    time.sleep(0.1)
                elapsed = time.perf_counter() - start
                with store.db() as db:
                    rows = db.execute("SELECT result FROM cases").fetchall()
                cases = [json.loads(r["result"]) for r in rows]
                codes = {f["code"] for case in cases for f in case["findings"]}
                expected = set(fixture["expected_codes"])
                docs = store.documents()
                truth = fixture.get("golden_extractions", [])
                correct = total = 0
                for golden in truth:
                    actual = next(
                        (
                            d["data"]
                            for d in docs
                            if d["data"] and d["data"]["number"] == golden["number"]
                        ),
                        {},
                    )
                    for key, value in golden.items():
                        total += 1
                        correct += actual.get(key) == value
                results.append(
                    {
                        "case": fixture["name"],
                        "seconds": elapsed,
                        "expected_codes": sorted(expected),
                        "actual_codes": sorted(codes),
                        "true_positive": len(codes & expected),
                        "false_positive": len(codes - expected),
                        "false_negative": len(expected - codes),
                        "passed": codes == expected
                        and bool(cases)
                        and all(
                            c.get("analysis_state") == "awaiting_approval"
                            for c in cases
                        ),
                        "extraction_correct_fields": correct,
                        "extraction_total_fields": total,
                        "documents_ready": sum(d["state"] == "ready" for d in docs),
                        "documents_total": len(docs),
                        "analysis_failed": any(
                            c.get("analysis_state") == "failed" for c in cases
                        ),
                    }
                )
                workflow.close()
                service.close()
    durations = sorted(r["seconds"] for r in results)
    tp = sum(r["true_positive"] for r in results)
    fp = sum(r["false_positive"] for r in results)
    fn = sum(r["false_negative"] for r in results)
    extraction_total = sum(r["extraction_total_fields"] for r in results)
    # ru_maxrss is a high-water mark for the process, not a per-case delta.
    divisor = 1024**2 if sys.platform == "darwin" else 1024
    return {
        "dataset_version": fixtures["version"],
        "mode": settings.mode,
        "backend": settings.backend,
        "model": settings.model,
        "platform": platform.platform(),
        "python": sys.version,
        "dependencies": {
            p: importlib.metadata.version(p)
            for p in ("langgraph", "scikit-learn", "pydantic", "pypdf")
        },
        "repeats": repeats,
        "cases_passed": sum(r["passed"] for r in results),
        "case_runs": len(results),
        "precision": tp / (tp + fp) if tp + fp else 1,
        "recall": tp / (tp + fn) if tp + fn else 1,
        "extraction_field_accuracy": sum(
            r["extraction_correct_fields"] for r in results
        )
        / extraction_total
        if extraction_total
        else None,
        "latency_seconds": {
            "median": statistics.median(durations),
            "p95": durations[min(len(durations) - 1, int(len(durations) * 0.95))],
        },
        "peak_process_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        / divisor
        if resource
        else None,
        "peak_child_rss_mb": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        / divisor
        if resource
        else None,
        "memory_measurement": "POSIX process high-water RSS"
        if resource
        else "Unavailable on this platform; no memory value was estimated",
        "results": results,
        "limitations": [
            "Synthetic structured fixtures are not a real-world extraction benchmark. Add representative PDFs and golden extractions.",
            "Language-model explanation quality requires blinded human adjudication; agreement from another model is not ground truth.",
            "Use a fresh process per mode for meaningful peak memory comparisons.",
            "These results do not establish M1 8GB performance.",
        ],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="datasets/v1/cases.json")
    p.add_argument("--config")
    p.add_argument(
        "--mode", choices=["rules", "single_agent", "multi_agent"], default="rules"
    )
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--output", default="benchmarks/results/rules.json")
    args = p.parse_args()
    if args.repeats < 1:
        p.error("repeats must be positive")
    settings = Settings.load(args.config).model_copy(update={"mode": args.mode})
    result = run(args.data, settings, args.repeats)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k != "results"}, indent=2))
