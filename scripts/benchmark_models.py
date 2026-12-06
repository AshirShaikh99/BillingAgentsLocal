"""Run actual local providers on extraction, typed tool choice, and grounded explanations."""

import argparse
import json
import time
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from invoice_workspace.config import Settings
from invoice_workspace.diagnostics import local_model_manifest
from invoice_workspace.grounding import explanation_issues
from invoice_workspace.inference import ModelService, parse_json, structured_schema
from invoice_workspace.models import Document
from invoice_workspace.workflow import EXTRACTION_TASK, SYSTEM, Citation, Investigation


class Explanation(BaseModel):
    verdict: Literal["missing_evidence"]
    billed: Decimal
    supported: Decimal
    explanation: str
    citations: list[Citation]


TASKS = [
    (
        "extraction",
        Document,
        {
            "text": "Invoice I-100. Supplier Example Supply. Order P-100. Date 2026-12-01. Currency USD. SKU DESK, Office desk, quantity 10 each, unit price 500.00. Subtotal 5000.00, tax 0.00, total 5000.00. Page 1."
        },
    ),
    (
        "tool_selection",
        Investigation,
        {
            "instruction": "Request exactly one read-only search_documents call with a useful query for the missing delivery record. Do not invent results.",
            "invoice": "I-100",
            "order": "P-100",
            "missing": "delivery record",
        },
    ),
    (
        "explanation",
        Explanation,
        {
            "facts": {
                "invoice": "I-100",
                "billed": "5000",
                "supported": "4000",
                "currency": "USD",
                "meaning": "Missing delivery evidence is not proof of overbilling or fraud",
            },
            "sources": [
                {"document_id": "invoice", "page": 1},
                {"document_id": "delivery", "page": 1},
            ],
        },
    ),
]


def passes_contract(name, result):
    if name == "extraction":
        text = TASKS[0][2]["text"].casefold()
        line = result["lines"][0]
        quote = line.get("evidence", "").casefold()
        return (
            result["kind"] == "invoice"
            and result["number"] == "I-100"
            and result["supplier"] == "Example Supply"
            and result["order_number"] == "P-100"
            and result["currency"] == "USD"
            and Decimal(result["total"]) == 5000
            and len(result["lines"]) == 1
            and Decimal(line["quantity"]) == 10
            and Decimal(line["unit_price"]) == 500
            and line["sku"] == "DESK"
            and line["page"] == 1
            and bool(quote)
            and quote in text
            and "office desk" in quote
            and "10" in quote
            and "500" in quote
            and bool(result.get("total_evidence"))
            and result["total_evidence"].casefold() in text
            and "5000" in result["total_evidence"]
        )
    if name == "tool_selection":
        return (
            result["tool"] == "search_documents"
            and bool(result["query"].strip())
            and not result["citations"]  # No search results have been supplied yet.
        )
    return (
        Decimal(result["billed"]) == 5000
        and Decimal(result["supported"]) == 4000
        and bool(result["explanation"].strip())
        and bool(result["citations"])
        and not explanation_issues(
            result["explanation"],
            {"billed": "5000", "recorded": "4000", "difference": "1000"},
        )
        and all(
            c.get("document_id") in {"invoice", "delivery"} and c.get("page") == 1
            for c in result["citations"]
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("configs", nargs="+")
    p.add_argument("--output", default="benchmarks/results/providers.json")
    args = p.parse_args()
    reports = []
    for config in args.configs:
        settings = Settings.load(config)
        if settings.backend == "none":
            raise ValueError(
                "Provider benchmark requires an actual configured local model"
            )
        service = ModelService(settings)
        tests = []
        for name, schema, evidence in TASKS:
            start = time.perf_counter()
            output = None
            usage = {}
            try:
                output, usage = service.generate(
                    [
                        {"role": "system", "content": SYSTEM},
                        {
                            "role": "user",
                            "content": json.dumps(
                                {
                                    "task": EXTRACTION_TASK
                                    if name == "extraction"
                                    else name,
                                    "schema": structured_schema(schema),
                                    "evidence": evidence,
                                }
                            ),
                        },
                    ],
                    response_schema=structured_schema(schema),
                )
                result = schema.model_validate(parse_json(output)).model_dump(
                    mode="json"
                )
                passed = passes_contract(name, result)
                tests.append(
                    {
                        "task": name,
                        "passed": passed,
                        "seconds": time.perf_counter() - start,
                        "usage": usage,
                        "output": result,
                    }
                )
            except Exception as exc:
                tests.append(
                    {
                        "task": name,
                        "passed": False,
                        "seconds": time.perf_counter() - start,
                        "error": str(exc),
                        "raw_output": output,
                        "usage": usage,
                    }
                )
        service.close()
        reports.append(
            {
                "config": config,
                "prompt_contract": "compact-schema-v4-application-extraction-prompt",
                "manifest": local_model_manifest(settings),
                "tasks": tests,
                "automated_contracts_passed": all(t["passed"] for t in tests),
                "human_explanation_review_required": True,
            }
        )
    qualified = [r for r in reports if r["automated_contracts_passed"]]
    recommended = (
        min(qualified, key=lambda r: sum(t["seconds"] for t in r["tasks"]))["config"]
        if qualified
        else None
    )
    result = {
        "candidates": reports,
        "provisional_fastest_passing_configuration": recommended,
        "selected_default": None,
        "selection_requires": "Human review of explanations, model license, representative extraction and measured hardware fit. No model is activated automatically.",
    }
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2))
    print(target)
