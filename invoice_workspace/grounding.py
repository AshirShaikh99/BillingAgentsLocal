"""Independent checks on generated claims; passing is not proof of semantic truth."""

import re
from decimal import Decimal


def evidence_summary(result):
    """Build a factual explanation directly from the current verified result."""
    currency = result.get("currency", "")
    text = (
        f"Invoice {result.get('number', '')}: billed {currency} {result['billed']}. "
        f"Available delivery records support {currency} {result['recorded']}. "
        f"The numerical difference is {currency} {result['difference']}. "
    )
    findings = result.get("findings", [])
    text += (
        " ".join(f["detail"] for f in findings[:5])
        if findings
        else "No deterministic discrepancies were found. Review the original documents before approving."
    )
    if any(f.get("category") == "missing_supporting_evidence" for f in findings):
        text += " Missing records do not establish actual non-delivery."
    refs = {}
    for finding in findings:
        for ref in finding.get("refs", []):
            if ref.get("document_id") in result.get("document_ids", []):
                refs[(ref["document_id"], ref["page"])] = ref
    if not refs and result.get("document_ids"):
        refs[(result["document_ids"][0], 1)] = {
            "document_id": result["document_ids"][0],
            "page": 1,
            "number": result.get("number", ""),
        }
    return {"answer": text, "citations": list(refs.values()), "method": "deterministic"}


def search_local_documents(documents, query, limit=8):
    """Rank approved local records by literal identifiers and query terms."""
    terms = set(re.findall(r"[\w]+(?:[-./][\w]+)*", query.casefold()))
    terms -= {"the", "for", "and", "find", "search", "please", "a", "an", "of", "to"}
    if not terms:
        return []
    ranked = []
    for document in documents:
        data = document["data"]
        identifiers = {
            str(data.get(key, "")).casefold()
            for key in ("number", "order_number", "supplier_id")
        }
        identifiers.add(document["id"].casefold())
        text = str(data).casefold()
        words = set(re.findall(r"[\w]+(?:[-./][\w]+)*", text))
        score = 10 * len(terms & identifiers) + len(terms & words)
        if query.casefold().strip() in text:
            score += 5
        if score:
            ranked.append((score, document["id"], document))
    ranked.sort(key=lambda row: (-row[0], row[1]))
    return [{"id": doc["id"], "data": doc["data"]} for _, _, doc in ranked[:limit]]


def model_facts(result):
    """Name recorded quantities explicitly at the model boundary."""
    return {
        **{
            key: value
            for key, value in result.items()
            if key
            not in {
                "investigation",
                "agent_review",
                "analysis_error",
                "match_proposals",
            }
        },
        "evidence_semantics": "Recorded delivery quantities describe available documents only. Zero recorded quantity does not establish actual non-delivery. Findings describe evidence gaps, not physical delivery outcomes.",
        "lines": [
            {
                **{k: v for k, v in line.items() if k != "delivered"},
                "recorded_delivery_quantity": line.get("delivered"),
            }
            for line in result.get("lines", [])
        ],
        "findings": [
            {k: v for k, v in finding.items() if k != "code"}
            for finding in result.get("findings", [])
        ],
    }


def explanation_issues(text, result):
    issues = []
    # Allow explicit disclaimers, while withholding unsupported allegations.
    neutral = re.sub(
        r"(?i)(?:not (?:proof|evidence) of|does not (?:prove|establish)|no evidence of|cannot (?:prove|establish)|no conclusion about)\s+(?:actual\s+)?(?:fraud|overbilling|overbilled|wrongdoing)",
        "",
        text,
    )
    if re.search(
        r"(?i)\b(fraud|fraudulent|overbilling|overbilled|criminal|wrongdoing)\b",
        neutral,
    ):
        issues.append(
            "Unsupported allegation; describe numerical differences or missing evidence neutrally"
        )
    if re.search(
        r"(?i)\b(?:undelivered|(?:zero|0|no)\s+(?:delivered\s+units|units\s+delivered|items\s+delivered)|delivered\s+(?:as\s+)?(?:0|zero)\b|(?:were|was)\s+not\s+delivered\b)",
        text,
    ):
        issues.append(
            "Actual non-delivery is not established by missing records; describe recorded quantities only"
        )
    amounts = set()
    keys = {
        "billed",
        "recorded",
        "difference",
        "unit_price",
        "amount",
        "net",
        "computed_tax",
        "subtotal",
        "tax_total",
        "total",
        "tax_amount",
        "discount",
        "line_total",
    }

    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in keys and item is not None:
                    try:
                        amounts.add(Decimal(str(item)))
                    except Exception:
                        pass
                if isinstance(item, (dict, list)):
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(result)
    currencies = {"USD", "EUR", "GBP"}
    if result.get("currency"):
        currencies.add(result["currency"])
    currency_pattern = "|".join(re.escape(code) for code in sorted(currencies))
    values = re.findall(
        rf"(?:[$€£]|\b(?:{currency_pattern}))\s*([+-]?\d[\d,]*(?:\.\d+)?)", text
    )
    values += re.findall(
        rf"(?<![\w.])([+-]?\d[\d,]*(?:\.\d+)?)\s*(?:{currency_pattern})\b", text
    )
    for value in values:
        if Decimal(value.replace(",", "")) not in amounts:
            issues.append("Monetary claim not present in the verified review package")
    return issues
