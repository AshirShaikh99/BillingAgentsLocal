import copy
from decimal import Decimal

from invoice_workspace.models import Document
from invoice_workspace.policy import ReconciliationPolicy
from invoice_workspace.reconcile import reconcile


def docs():
    record = {
        "kind": "invoice",
        "number": "I-1",
        "supplier": "Example",
        "order_number": "P-1",
        "currency": "USD",
        "date": "2026-12-01",
        "subtotal": "90",
        "tax_total": "9",
        "total": "99",
        "lines": [
            {
                "sku": "X",
                "description": "Part",
                "quantity": "2",
                "unit_price": "50",
                "discount": "10",
                "tax_rate": ".1",
                "tax_amount": "9",
                "line_total": "99",
                "unit": "each",
            }
        ],
    }
    result = []
    for index, kind in enumerate(["invoice", "purchase_order", "delivery"]):
        data = copy.deepcopy(record)
        data["kind"] = kind
        data["number"] = str(index)
        result.append(
            {
                "id": str(index),
                "data": Document.model_validate(data).model_dump(mode="json"),
                "metadata": {"pages": 1},
                "filename": kind + ".json",
            }
        )
    return result


def test_decimal_discount_tax_and_subtotal_are_verified():
    records = docs()
    result = reconcile(records[0], records)
    assert result["status"] == "matched"
    assert Decimal(result["billed"]) == 99 and Decimal(result["recorded"]) == 99
    assert Decimal(result["computed_tax"]) == 9
    records[0]["data"]["lines"][0]["tax_amount"] = "10"
    assert any(
        f["code"] == "tax_mismatch"
        and f["category"] == "confirmed_numerical_discrepancy"
        for f in reconcile(records[0], records)["findings"]
    )


def test_units_are_not_silently_converted():
    records = docs()
    records[2]["data"]["lines"][0]["unit"] = "box"
    result = reconcile(records[0], records)
    assert Decimal(result["recorded"]) == 0
    assert any(
        f["code"] == "unit_mismatch" and f["category"] == "policy_exception"
        for f in result["findings"]
    )
    records[2]["data"]["lines"][0]["unit"] = "ea"
    assert reconcile(records[0], records)["status"] == "matched"


def test_tolerance_is_explicit_and_versioned():
    records = docs()
    records[0]["data"]["lines"][0]["quantity"] = "2.001"
    policy = ReconciliationPolicy(
        version="test",
        quantity_tolerance=".01",
        amount_tolerance="1",
        tax_tolerance="1",
    )
    result = reconcile(records[0], records, policy)
    assert "undelivered" not in {f["code"] for f in result["findings"]}
    assert result["policy"]["version"] == "test"
    assert result["policy"]["quantity_tolerance"] == "0.01"


def test_blank_product_identifiers_do_not_prove_a_match():
    records = docs()
    for record in records:
        record["data"]["lines"][0]["sku"] = ""
    result = reconcile(records[0], records)
    assert Decimal(result["recorded"]) == 0
    assert "missing_identifier" in {f["code"] for f in result["findings"]}


def test_document_discount_is_after_line_tax_and_allocated():
    records = docs()
    for record in records:
        record["data"]["discount"] = "9"
        record["data"]["total"] = "90"
    assert Decimal(reconcile(records[0], records)["recorded"]) == 90


def test_line_tax_rounding_does_not_create_false_aggregate_discrepancy():
    records = docs()
    for record in records:
        record["data"]["lines"] = [
            {
                "sku": "X",
                "description": "Small part",
                "quantity": "1",
                "unit_price": "1.65",
                "discount": "0",
                "tax_rate": ".1",
                "tax_amount": ".17",
                "line_total": "1.82",
                "page": 1,
                "unit": "each",
            }
            for _ in range(20)
        ]
        record["data"].update(subtotal="33", tax_total="3.40", total="36.40")
    result = reconcile(records[0], records)
    assert result["status"] == "matched"
    assert Decimal(result["computed_tax"]) == Decimal("3.40")


def test_explicit_supplier_identity_can_match_different_display_names():
    records = docs()
    for record in records:
        record["data"]["supplier_id"] = "SUP-1"
    records[1]["data"]["supplier"] = "Example Trading Limited"
    assert reconcile(records[0], records)["status"] == "matched"
    records[1]["data"]["supplier_id"] = "SUP-OTHER"
    assert "missing_order" in {
        f["code"] for f in reconcile(records[0], records)["findings"]
    }
