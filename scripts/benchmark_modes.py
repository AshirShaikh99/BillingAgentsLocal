"""Compare real single/multi-agent runs on identical synthetic source records."""

import argparse
import hashlib
import json
import platform
import tempfile
import time
from pathlib import Path

from invoice_workspace.config import Settings
from invoice_workspace.demo import samples
from invoice_workspace.diagnostics import local_model_manifest
from invoice_workspace.inference import ModelService
from invoice_workspace.models import Document
from invoice_workspace.store import Store
from invoice_workspace.workflow import Workflow


def benchmark(settings):
    if settings.backend == "none":
        raise ValueError("Select an actual local provider for this comparison")
    documents = [
        {
            "id": f"source-{i}",
            "filename": name,
            "data": Document.model_validate_json(content).model_dump(mode="json"),
            "metadata": {"pages": 1, "method": "structured_json"},
        }
        for i, (name, content) in enumerate(samples())
    ]
    reports = []
    # Each run starts a fresh shared model service, so cold-start conditions match.
    for mode in ["single_agent", "multi_agent"]:
        configured = settings.model_copy(update={"mode": mode})
        with tempfile.TemporaryDirectory(prefix="invoice-mode-") as directory:
            store = Store(directory)
            service = ModelService(configured)
            workflow = Workflow(store, configured, service)
            started = time.perf_counter()
            report = {"mode": mode}
            try:
                fingerprint = hashlib.sha256(json.dumps(documents).encode()).hexdigest()
                state = workflow.run_case(documents[0], documents, fingerprint)
                facts = state["result"]
                investigation = state["investigation"]
                review = state["review"]
                report.update(
                    runtime_passed=True,
                    facts={k: facts[k] for k in ["billed", "recorded", "difference"]},
                    finding_codes=sorted(f["code"] for f in facts["findings"]),
                    investigation=investigation,
                    review=review,
                    calls=workflow.calls,
                    explanation_passed_independent_checks=not investigation.get(
                        "verification_failed", False
                    ),
                    review_performed=review.get("performed", False),
                    durable_human_pause=workflow.cases.get_state(
                        {"configurable": {"thread_id": state["thread_id"]}}
                    ).next
                    == ("human_decision",),
                )
            except Exception as exc:
                report.update(runtime_passed=False, error=str(exc))
            finally:
                report["seconds"] = time.perf_counter() - started
                workflow.close()
                service.close()
            reports.append(report)
    same = all(r.get("runtime_passed") for r in reports) and (
        reports[0]["facts"] == reports[1]["facts"]
        and reports[0]["finding_codes"] == reports[1]["finding_codes"]
    )
    return {
        "platform": platform.platform(),
        "model": local_model_manifest(settings),
        "synthetic": True,
        "identical_source_records": True,
        "runs": reports,
        "financial_parity": same,
        "default": "single_agent",
        "selection_reason": "Additional model review does not replace independent checks. Keep the simpler default until representative human assessment demonstrates a benefit.",
        "human_quality_comparison_completed": False,
        "limitations": "One synthetic case; automated grounding and runtime comparison, not representative model accuracy or human quality assessment.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    parser.add_argument("--output", default="benchmarks/results/agent-modes.json")
    args = parser.parse_args()
    result = benchmark(Settings.load(args.config))
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2))
    print(target)
