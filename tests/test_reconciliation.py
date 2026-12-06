import copy
from decimal import Decimal

from invoice_workspace.demo import samples
from invoice_workspace.models import Document
from invoice_workspace.reconcile import reconcile


def records():
    return [
        {
            "id": str(i),
            "filename": name,
            "state": "ready",
            "data": Document.model_validate_json(content).model_dump(mode="json"),
            "metadata": {"pages": 1},
        }
        for i, (name, content) in enumerate(samples())
    ]


def test_brief_example_has_evidence_for_two_missing_items():
    docs = records()
    result = reconcile(docs[0], docs)
    assert Decimal(result["billed"]) == 5000
    assert Decimal(result["recorded"]) == 4000
    assert Decimal(result["difference"]) == 1000
    assert len([f for f in result["findings"] if f["code"] == "undelivered"]) == 2
    assert all(f["refs"] for f in result["findings"])


def test_partial_deliveries_aggregate_and_resolve():
    docs = records()
    docs[2]["data"]["lines"] = copy.deepcopy(docs[0]["data"]["lines"])
    docs[2]["data"]["total"] = "2500"
    for item in docs[2]["data"]["lines"]:
        item["quantity"] = "5"
    partial = reconcile(docs[0], docs)
    assert Decimal(partial["recorded"]) == 2500
    second = copy.deepcopy(docs[2])
    second["id"] = "second"
    second["data"]["number"] = "DEL-SECOND"
    docs.append(second)
    result = reconcile(docs[0], docs)
    assert result["status"] == "matched"
    assert Decimal(result["recorded"]) == 5000


def test_repeated_skus_do_not_reuse_delivery_quantity():
    docs = records()
    docs[0]["data"]["lines"] = [
        copy.deepcopy(docs[0]["data"]["lines"][0]) for _ in range(2)
    ]
    docs[0]["data"]["total"] = "5000"
    result = reconcile(docs[0], docs)
    assert Decimal(result["recorded"]) == 2500
    assert sum(Decimal(item["covered"]) for item in result["lines"]) == 10


def test_each_repeated_sku_price_is_checked():
    docs = records()
    docs[0]["data"]["lines"] = [
        copy.deepcopy(docs[0]["data"]["lines"][0]) for _ in range(2)
    ]
    docs[0]["data"]["lines"][1]["unit_price"] = "251"
    assert "price_mismatch" in {f["code"] for f in reconcile(docs[0], docs)["findings"]}


def test_currency_documents_are_excluded_from_coverage():
    docs = records()
    docs[2]["data"]["currency"] = "EUR"
    result = reconcile(docs[0], docs)
    assert Decimal(result["recorded"]) == 0
    assert "currency_mismatch" in {f["code"] for f in result["findings"]}


def test_duplicates_and_multiple_invoices_require_review():
    docs = records()
    duplicate = copy.deepcopy(docs[2])
    duplicate["id"] = "duplicate"
    docs.append(duplicate)
    inv = copy.deepcopy(docs[0])
    inv["id"] = "otherinvoice"
    inv["data"]["number"] = "INV-OTHER"
    docs.append(inv)
    codes = {f["code"] for f in reconcile(docs[0], docs)["findings"]}
    assert {"duplicate_record", "shared_order"} <= codes


def test_human_mapping_preserves_original_sku():
    docs = records()
    docs[0]["data"]["lines"][0]["sku"] = "OTHER-CODE"
    docs[0]["mappings"] = [{"invoice_line": 0, "order_id": "1", "order_line": 0}]
    result = reconcile(docs[0], docs)
    assert result["lines"][0]["sku"] == "OTHER-CODE"
    assert result["lines"][0]["matched_sku"] == "DSK-01"
    assert result["lines"][0]["human_mapped"]


def test_decimal_arithmetic_has_no_float_drift():
    docs = records()
    for d in docs:
        d["data"]["lines"] = [
            {
                "sku": "X",
                "description": "Part",
                "quantity": "3",
                "unit_price": "0.10",
                "page": 1,
            }
        ]
        d["data"]["total"] = "0.30"
    result = reconcile(docs[0], docs)
    assert Decimal(result["recorded"]) == Decimal(".30")
    assert not result["findings"]
