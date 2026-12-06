"""Real local OCR/model → review/correction → approval/export on synthetic evidence."""

import argparse
import json
import socket
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from invoice_workspace.api import create_app
from invoice_workspace.config import Settings

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument(
        "--mode", choices=["rules", "single_agent", "multi_agent"], default="rules"
    )
    parser.add_argument(
        "--question",
        action="store_true",
        help="Also exercise grounded local-model questions",
    )
    parser.add_argument("--expect-network-denied", action="store_true")
    parser.add_argument("--output", default="benchmarks/results/local-pipeline.json")
    args = parser.parse_args()
    settings = Settings.load(args.config).model_copy(
        update={
            "ocr": True,
            "ocr_artifacts": str(Path("models/docling").resolve()),
            "mode": args.mode,
        }
    )
    source = Path("datasets/v1/scans/invoice.pdf")
    gold = {
        "kind": "invoice",
        "number": "INV-TEST",
        "supplier": "EXAMPLE SUPPLY",
        "order_number": "PO-TEST",
        "currency": "USD",
        "date": "2026-12-01",
        "total": "5000",
        "lines": [
            {
                "sku": "DESK1",
                "description": "Office desk",
                "quantity": "10",
                "unit_price": "500",
                "page": 1,
            }
        ],
    }
    started = time.perf_counter()
    report = {
        "synthetic": True,
        "config": settings.model_dump(mode="json"),
        "automatic_extraction_qualified": False,
        "human_correction_simulated": True,
    }
    try:
        if args.expect_network_denied:
            with socket.socket() as probe:
                probe.settimeout(1)
                try:
                    probe.connect(("127.0.0.1", 9))
                except PermissionError:
                    report["network_control"] = (
                        "OS denied outbound socket connection before the complete local pipeline"
                    )
                else:
                    raise AssertionError(
                        "Expected an OS permission denial for outbound sockets"
                    )
        with (
            tempfile.TemporaryDirectory(prefix="invoice-pipeline-") as root,
            TestClient(create_app(root, settings=settings)) as client,
        ):
            ident = client.post(
                "/api/documents", files={"file": ("invoice.pdf", source.read_bytes())}
            ).json()["id"]
            for kind, number, quantity, total in [
                ("purchase_order", "PO-TEST", "10", "5000"),
                ("delivery", "DEL-TEST", "8", "4000"),
            ]:
                document = {
                    **gold,
                    "kind": kind,
                    "number": number,
                    "total": total,
                    "lines": [{**gold["lines"][0], "quantity": quantity}],
                }
                response = client.post(
                    "/api/documents",
                    files={"file": (number + ".json", json.dumps(document).encode())},
                )
                response.raise_for_status()
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                ws = client.get("/api/workspace").json()
                doc = next(d for d in ws["documents"] if d["id"] == ident)
                if doc["state"] in {"ready", "needs_input", "failed"}:
                    break
                time.sleep(0.25)
            else:
                raise TimeoutError("Native extraction did not finish")
            report["initial_extraction_state"] = doc["state"]
            report["initial_extraction_error"] = doc["error"]
            report["automatic_candidate"] = doc["data"]
            response = client.put(
                "/api/documents/" + ident,
                json=gold,
                headers={"If-Match": doc["revision"]},
            )
            response.raise_for_status()
            while time.monotonic() < deadline:
                ws = client.get("/api/workspace").json()
                case = next((c for c in ws["cases"] if c["id"] == ident), None)
                if case and case.get("analysis_state") == "awaiting_approval":
                    break
                time.sleep(0.25)
            else:
                raise TimeoutError("Corrected case did not reach review")
            assert Decimal(case["billed"]) == 5000 and Decimal(case["recorded"]) == 4000
            response = client.post(
                f"/api/cases/{ident}/approval",
                json={"approved": True, "updated": case["updated"]},
            )
            response.raise_for_status()
            exported = client.get(f"/api/cases/{ident}/report")
            exported.raise_for_status()
            if args.question:
                answer = client.post(
                    f"/api/cases/{ident}/question",
                    json={
                        "question": "What do the available delivery records support, and what evidence is missing?"
                    },
                )
                answer.raise_for_status()
                report["question"] = answer.json()
            report.update(
                passed=True,
                billed=case["billed"],
                recorded=case["recorded"],
                difference=case["difference"],
                report_approved=exported.json()["report_approved"],
                source_documents=len(case["document_ids"]),
                investigation=case.get("investigation"),
                review=case.get("agent_review"),
            )
    except Exception as exc:
        report.update(passed=False, error=str(exc))
    report["seconds"] = time.perf_counter() - started
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2))
    print(
        json.dumps(
            {
                k: v
                for k, v in report.items()
                if k not in {"automatic_candidate", "config"}
            },
            indent=2,
        )
    )
    sys.exit(0 if report["passed"] else 1)
