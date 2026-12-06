"""Independent verification of quantities, units, prices, discounts, taxes and totals."""

import hashlib
import json
from decimal import Decimal

from .finance import financial_arithmetic
from .policy import ReconciliationPolicy

D = Decimal
ZERO = D(0)


@financial_arithmetic
def net(line):
    return D(str(line["quantity"])) * D(str(line.get("unit_price") or 0)) - D(
        str(line.get("discount", 0))
    )


@financial_arithmetic
def tax(line, currency="USD", policy=None):
    policy = policy or ReconciliationPolicy()
    rate = D(str(line.get("tax_rate", 0)))
    return (
        policy.money(net(line) * rate, currency)
        if rate
        else D(str(line.get("tax_amount") or 0))
    )


@financial_arithmetic
def amount(line, currency="USD", policy=None):
    return net(line) + tax(line, currency, policy)


@financial_arithmetic
def totals(data, policy=None):
    subtotal = sum((net(item) for item in data["lines"]), ZERO)
    tax_total = sum(
        (tax(item, data["currency"], policy) for item in data["lines"]), ZERO
    )
    return subtotal, tax_total, subtotal + tax_total - D(str(data.get("discount", 0)))


CATEGORIES = {
    "undelivered": "missing_supporting_evidence",
    "missing_order": "missing_supporting_evidence",
    "missing_delivery": "missing_supporting_evidence",
    "ambiguous_order": "ambiguous_match",
    "item_not_ordered": "ambiguous_match",
    "shared_order": "ambiguous_match",
    "missing_identifier": "ambiguous_match",
    "duplicate_record": "ambiguous_match",
    "currency_mismatch": "policy_exception",
    "unit_mismatch": "policy_exception",
    "discount_invalid": "policy_exception",
    "extraction_review": "extraction_uncertainty",
    "invalid_reference": "extraction_uncertainty",
    "tax_basis_missing": "extraction_uncertainty",
}


@financial_arithmetic
def reconcile(invoice, documents, policy=None):
    policy = policy or ReconciliationPolicy()
    data = invoice["data"]
    related = [
        d
        for d in documents
        if d["data"]
        and d["data"]["order_number"] == data["order_number"]
        and (
            (
                d["data"].get("supplier_id")
                and data.get("supplier_id")
                and d["data"]["supplier_id"] == data["supplier_id"]
            )
            or (
                d["data"]["supplier"].casefold() == data["supplier"].casefold()
                and not (
                    d["data"].get("supplier_id")
                    and data.get("supplier_id")
                    and d["data"]["supplier_id"] != data["supplier_id"]
                )
            )
        )
    ]
    orders = [d for d in related if d["data"]["kind"] == "purchase_order"]
    deliveries = [d for d in related if d["data"]["kind"] == "delivery"]
    invoices = [d for d in related if d["data"]["kind"] == "invoice"]
    findings = []
    items = []

    def ref(doc, line=None):
        return {
            "document_id": doc["id"],
            "number": doc["data"]["number"],
            "page": line.get("page", 1) if line else 1,
            "excerpt": line.get("evidence", "") if line else "",
        }

    def add(code, title, detail, refs, severity="warning"):
        finding = {
            "code": code,
            "title": title,
            "detail": detail,
            "refs": refs,
            "severity": severity,
            "category": CATEGORIES.get(code, "confirmed_numerical_discrepancy"),
        }
        finding["id"] = hashlib.sha256(
            json.dumps(finding, sort_keys=True).encode()
        ).hexdigest()[:20]
        findings.append(finding)

    monetary = [d for d in related if d["data"]["currency"] == data["currency"]]
    if len(monetary) != len(related):
        add(
            "currency_mismatch",
            "Currencies differ",
            "Different-currency documents are excluded from comparisons. No currency conversion has been performed.",
            [ref(d) for d in related],
        )
    orders = [d for d in orders if d in monetary]
    deliveries = [d for d in deliveries if d in monetary]
    if not orders:
        add(
            "missing_order",
            "Purchase order is missing",
            f"Add purchase order {data['order_number']} to verify agreed prices and quantities.",
            [ref(invoice)],
        )
    if not deliveries:
        add(
            "missing_delivery",
            "No delivery records",
            "Supporting delivery records are missing. This is not proof that delivery did not occur.",
            [ref(invoice)],
        )
    if len(orders) > 1:
        add(
            "ambiguous_order",
            "Multiple purchase orders",
            "Multiple records reference this order. Check for revisions or duplicates before relying on aggregate quantities.",
            [ref(d) for d in orders],
        )
    if len(invoices) > 1:
        add(
            "shared_order",
            "Multiple invoices reference this order",
            "Cross-invoice delivery allocation needs review. Each comparison uses the order’s full delivery quantity and does not establish payment eligibility.",
            [ref(d) for d in invoices],
        )
    identities = {}
    for doc in related:
        current = doc["data"]
        identities.setdefault((current["kind"], current["number"]), []).append(doc)
        subtotal, taxes, calculated = totals(current, policy)
        for field, value, tolerance, code, label in [
            (
                "subtotal",
                subtotal,
                policy.amount_tolerance,
                "subtotal_mismatch",
                "Subtotal differs",
            ),
            (
                "tax_total",
                taxes,
                policy.tax_tolerance,
                "tax_mismatch",
                "Tax total differs",
            ),
            (
                "total",
                calculated,
                policy.amount_tolerance,
                "arithmetic" if current["kind"] == "invoice" else "source_arithmetic",
                "Invoice total does not add up"
                if current["kind"] == "invoice"
                else "Source total does not add up",
            ),
        ]:
            stated = current.get(field)
            if stated is not None and abs(D(str(stated)) - value) > tolerance:
                add(
                    code,
                    label,
                    f"{current['number']}: computed {field} {value:.4f}; stated {stated}. Policy tolerance {tolerance}.",
                    [ref(doc)],
                    "error",
                )
        if D(str(current.get("discount", 0))) > subtotal + taxes:
            add(
                "discount_invalid",
                "Document discount exceeds value",
                f"{current['number']} has a discount larger than its computed line value.",
                [ref(doc)],
                "error",
            )
        for line in current["lines"]:
            if net(line) < 0:
                add(
                    "discount_invalid",
                    "Line discount exceeds value",
                    f"{line['description']}: discount exceeds quantity × unit price.",
                    [ref(doc, line)],
                    "error",
                )
            rate = D(str(line.get("tax_rate", 0)))
            if (
                line.get("tax_amount") is not None
                and rate
                and abs(D(str(line["tax_amount"])) - net(line) * rate)
                > policy.tax_tolerance
            ):
                add(
                    "tax_mismatch",
                    "Line tax differs",
                    f"{line['description']}: computed tax {net(line) * rate:.4f}; stated {line['tax_amount']}.",
                    [ref(doc, line)],
                    "error",
                )
            if line.get("tax_amount") and not rate:
                add(
                    "tax_basis_missing",
                    "Tax rate is missing",
                    f"{line['description']}: a tax amount is present without a rate. Verify its basis against the original.",
                    [ref(doc, line)],
                )
            if (
                line.get("line_total") is not None
                and abs(
                    D(str(line["line_total"]))
                    - amount(line, current["currency"], policy)
                )
                > policy.amount_tolerance
            ):
                add(
                    "line_total",
                    "Line total differs",
                    f"{line['description']}: computed {amount(line):.4f}; stated {line['line_total']}.",
                    [ref(doc, line)],
                    "error",
                )
            max_page = int(doc.get("metadata", {}).get("pages", 1))
            if line["page"] > max_page:
                add(
                    "invalid_reference",
                    "Source page needs correction",
                    f"{current['number']} references page {line['page']} beyond its {max_page} source pages.",
                    [ref(doc, line)],
                    "error",
                )
    for key, records in identities.items():
        if len(records) > 1:
            add(
                "duplicate_record",
                "Possible duplicate document",
                f"{key[1]} appears {len(records)} times. Recorded quantities may be counted more than once. Inspect the originals.",
                [ref(d) for d in records],
                "error",
            )
    by_id = {d["id"]: d for d in orders}
    canonical = {}
    for mapping in invoice.get("mappings", []):
        order = by_id.get(mapping["order_id"])
        if order and mapping["order_line"] < len(order["data"]["lines"]):
            canonical[mapping["invoice_line"]] = order["data"]["lines"][
                mapping["order_line"]
            ]["sku"]

    def key(index, line):
        return canonical.get(index, line["sku"]) or f"__missing_identifier_{index}"

    billed_by_sku = {}
    for index, line in enumerate(data["lines"]):
        sku = key(index, line)
        billed_by_sku[sku] = billed_by_sku.get(sku, ZERO) + D(str(line["quantity"]))
    checked = set()
    recorded = ZERO
    for index, line in enumerate(data["lines"]):
        sku = key(index, line)
        ol = [
            (d, item)
            for d in orders
            for item in d["data"]["lines"]
            if item["sku"] and item["sku"] == sku
        ]
        all_dl = [
            (d, item)
            for d in deliveries
            for item in d["data"]["lines"]
            if item["sku"] and item["sku"] == sku
        ]
        dl = [
            (d, item)
            for d, item in all_dl
            if policy.unit(item.get("unit", "each"))
            == policy.unit(line.get("unit", "each"))
        ]
        refs = [ref(invoice, line)] + [ref(d, item) for d, item in ol + all_dl]
        status = "matched"
        if len(dl) != len(all_dl):
            add(
                "unit_mismatch",
                "Delivery units differ",
                f"{line['description']}: delivery quantities in other units are excluded. No unit conversion is inferred.",
                refs,
            )
            status = "review"
        if any(
            policy.unit(item.get("unit", "each"))
            != policy.unit(line.get("unit", "each"))
            for _, item in ol
        ):
            add(
                "unit_mismatch",
                "Order units differ",
                f"{line['description']}: compare units before accepting a quantity match.",
                refs,
            )
            status = "review"
        delivered = sum((D(str(item["quantity"])) for _, item in dl), ZERO)
        qty = D(str(line["quantity"]))
        billed = billed_by_sku[sku]
        covered = min(billed, delivered) * qty / billed
        recorded += covered / qty * amount(line, data["currency"], policy)
        if not line["sku"] and index not in canonical:
            add(
                "missing_identifier",
                "Product identifier is missing",
                f"{line['description']}: similarity alone cannot establish a match. Review a model candidate or correct the identifier.",
                refs,
            )
            status = "review"
        if delivered + policy.quantity_tolerance < billed:
            status = "missing" if delivered == 0 else "partial"
            if sku not in checked:
                add(
                    "undelivered",
                    "No delivery record" if delivered == 0 else "Partial delivery",
                    f"{line['description']}: billed {billed:f} {line.get('unit', 'each')}; recorded {delivered:f}. {max(ZERO, billed - delivered):f} units lack supporting delivery evidence.",
                    refs,
                )
        if not ol and orders and sku not in checked:
            add(
                "item_not_ordered",
                "Item absent from purchase order",
                f"{line['description']}: no confirmed product identifier match. Description-based proposals need human review.",
                refs,
            )
            status = "review"
        if ol:
            ordered = sum(
                (
                    D(str(item["quantity"]))
                    for _, item in ol
                    if policy.unit(item.get("unit", "each"))
                    == policy.unit(line.get("unit", "each"))
                ),
                ZERO,
            )
            if billed > ordered + policy.quantity_tolerance and sku not in checked:
                add(
                    "over_ordered",
                    "Billed quantity exceeds recorded order",
                    f"SKU {line['sku']}: billed {billed:f}, recorded order quantity {ordered:f}. Verify revisions and units.",
                    refs,
                )
                status = "review"
            prices = {D(str(item["unit_price"])) for _, item in ol}
            if len(prices) != 1 or all(
                abs(D(str(line.get("unit_price") or 0)) - p) > policy.price_tolerance
                for p in prices
            ):
                add(
                    "price_mismatch",
                    "Unit price differs",
                    f"SKU {line['sku']}: billed {line['unit_price']}; recorded order prices {', '.join(map(str, sorted(prices)))}. Tolerance {policy.price_tolerance}.",
                    refs,
                )
                status = "review"
            rates = {D(str(item.get("tax_rate", 0))) for _, item in ol}
            if D(str(line.get("tax_rate", 0))) not in rates:
                add(
                    "tax_mismatch",
                    "Tax rate differs from order",
                    f"{line['description']}: billed tax rate {line.get('tax_rate', 0)}; recorded order rates {', '.join(map(str, sorted(rates)))}.",
                    refs,
                )
        checked.add(sku)
        items.append(
            {
                **line,
                "matched_sku": canonical.get(index, line["sku"]),
                "human_mapped": index in canonical,
                "delivered": str(delivered),
                "covered": str(covered),
                "net": str(net(line)),
                "computed_tax": str(tax(line, data["currency"], policy)),
                "amount": str(amount(line, data["currency"], policy)),
                "status": status,
                "refs": refs,
            }
        )
    subtotal, taxes, calculated = totals(data, policy)
    # Document-level discounts are applied after line taxes and allocated proportionally.
    before_discount = sum(
        (amount(item, data["currency"], policy) for item in data["lines"]), ZERO
    )
    if before_discount > 0:
        recorded *= (
            max(ZERO, before_discount - D(str(data.get("discount", 0))))
            / before_discount
        )
    stated = D(str(data["total"])) if data["total"] is not None else calculated
    fingerprint = hashlib.sha256(
        json.dumps(
            sorted([(d["id"], d["data"], d.get("mappings", [])) for d in related]),
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return {
        "id": invoice["id"],
        "number": data["number"],
        "supplier": data["supplier"],
        "order_number": data["order_number"],
        "date": data["date"],
        "currency": data["currency"],
        "billed": str(stated),
        "recorded": str(recorded),
        "difference": str(stated - recorded),
        "subtotal": str(subtotal),
        "computed_tax": str(taxes),
        "policy": policy.model_dump(mode="json"),
        "lines": items,
        "findings": findings,
        "document_ids": [d["id"] for d in related],
        "status": "needs_review" if findings else "matched",
        "fingerprint": fingerprint,
    }
