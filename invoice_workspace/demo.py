import json


def samples():
    base = dict(
        supplier="Northstar Supply Co.",
        order_number="PO-2088",
        currency="USD",
        date="2026-11-24",
    )
    lines = [
        dict(
            sku="DSK-01",
            description="Oak desk · natural finish",
            quantity="10",
            unit_price="250",
            page=1,
        ),
        dict(
            sku="CHR-02",
            description="Task chair · graphite",
            quantity="10",
            unit_price="150",
            page=1,
        ),
        dict(
            sku="LMP-03",
            description="Adjustable desk lamp",
            quantity="10",
            unit_price="60",
            page=1,
        ),
        dict(
            sku="ARM-04",
            description="Monitor arm · single",
            quantity="10",
            unit_price="40",
            page=1,
        ),
    ]
    docs = [
        {
            **base,
            "kind": "invoice",
            "number": "INV-1042",
            "total": "5000",
            "lines": lines,
        },
        {
            **base,
            "kind": "purchase_order",
            "number": "PO-2088",
            "total": "5000",
            "lines": lines,
        },
        {
            **base,
            "kind": "delivery",
            "number": "DEL-0916",
            "total": "4000",
            "lines": lines[:2],
        },
    ]
    for data in docs:
        yield data["number"] + ".json", json.dumps(data, indent=2).encode()
