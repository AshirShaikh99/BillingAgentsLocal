"""Repeat folder ingestion, approval/export and service restart for a bounded duration."""

import argparse
import json
import os
import platform
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from invoice_workspace.api import create_app
from invoice_workspace.demo import samples


def run(seconds):
    started = time.monotonic()
    cycles = 0
    report = {
        "platform": platform.platform(),
        "requested_seconds": seconds,
        "backend": "none",
    }
    try:
        with tempfile.TemporaryDirectory(prefix="invoice-soak-") as directory:
            root = Path(directory)
            incoming = root / "incoming"
            incoming.mkdir()
            while time.monotonic() - started < seconds:
                cycles += 1
                supplier = f"Synthetic supplier {cycles}"
                invoice = f"INV-{cycles}"
                # Reopening the service exercises recovery against retained state.
                with TestClient(
                    create_app(root / "workspace", watch=incoming)
                ) as client:
                    for name, content in samples():
                        data = json.loads(content)
                        data.update(supplier=supplier, order_number=f"PO-{cycles}")
                        data["number"] = (
                            invoice
                            if data["kind"] == "invoice"
                            else f"{data['kind']}-{cycles}"
                        )
                        path = incoming / f"{cycles}-{name}"
                        path.write_text(json.dumps(data))
                        mature = time.time() - 5
                        os.utime(path, (mature, mature))
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline:
                        ws = client.get("/api/workspace").json()
                        case = next(
                            (
                                c
                                for c in ws["cases"]
                                if c["number"] == invoice
                                and c.get("analysis_state") == "awaiting_approval"
                            ),
                            None,
                        )
                        if case:
                            break
                        time.sleep(0.1)
                    else:
                        raise TimeoutError("Watched case did not reach review")
                    assert case["billed"] == "5000" and case["recorded"] == "4000"
                    response = client.post(
                        f"/api/cases/{case['id']}/approval",
                        json={"approved": True, "updated": case["updated"]},
                    )
                    response.raise_for_status()
                    exported = client.get(f"/api/cases/{case['id']}/report")
                    exported.raise_for_status()
                    assert exported.json()["report_approved"] is True
                    assert len(ws["documents"]) == cycles * 3
                    assert not client.get("/api/health").json()["worker_error"]
            report.update(passed=True, documents=cycles * 3, approved_reports=cycles)
    except Exception as exc:
        report.update(passed=False, error=str(exc))
    report.update(
        cycles=cycles,
        seconds=time.monotonic() - started,
        limitations="Synthetic structured records with repeated orderly restart; no OCR/model workload, power loss or multi-day reliability claim.",
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--output", default="benchmarks/results/worker-soak.json")
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("seconds must be positive")
    result = run(args.seconds)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["passed"] else 1)
