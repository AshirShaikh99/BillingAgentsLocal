"""Actual scanned-PDF Docling smoke test. Requires downloaded local OCR assets."""

import argparse
import json
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from invoice_workspace.extraction import extract_pdf


def fixture(path):
    image = Image.new("RGB", (1500, 1900), "white")
    draw = ImageDraw.Draw(image)
    font = (
        ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 36)
        if Path("/System/Library/Fonts/Supplemental/Arial.ttf").exists()
        else ImageFont.load_default(size=36)
    )
    lines = [
        "EXAMPLE SUPPLY",
        "INVOICE INV-TEST",
        "Purchase order: PO-TEST",
        "Date: 2026-12-01",
        "Currency: USD",
        "",
        "SKU       Description       Qty       Unit price       Total",
        "DESK1     Office desk        10        500.00           5000.00",
        "",
        "Subtotal: 5000.00",
        "Tax: 0.00",
        "Total: 5000.00",
    ]
    for index, line in enumerate(lines):
        draw.text((80, 90 + index * 95), line, font=font, fill="black")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PDF", resolution=150)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifacts", default="models/docling")
    parser.add_argument("--output", default="benchmarks/results/ocr-m1-8gb.json")
    args = parser.parse_args()
    source = Path("datasets/v1/scans/invoice.pdf")
    fixture(source)
    start = time.perf_counter()
    try:
        result = extract_pdf(
            source, artifacts=args.artifacts, timeout=180, filename=source.name
        )
        text = "\n".join(p["text"] for p in result["pages"])
        checks = {
            token: token.casefold() in text.casefold()
            for token in ["EXAMPLE SUPPLY", "INV-TEST", "PO-TEST", "5000", "DESK1"]
        }
        report = {
            "runtime_succeeded": True,
            "document": str(source),
            "hardware": {"cpu": "Apple M1", "ram_bytes": 8589934592},
            "seconds": time.perf_counter() - start,
            "passed": all(checks.values()),
            "checks": checks,
            "pages": result["pages"],
            "confidence": result.get("confidence"),
            "source_blocks": result.get("blocks"),
            "offline_assets": str(Path(args.artifacts).resolve()),
            "limitations": "One synthetic scanned page; not a representative accuracy benchmark.",
        }
    except Exception as exc:
        report = {
            "passed": False,
            "seconds": time.perf_counter() - start,
            "error": str(exc),
        }
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2))
    print(
        json.dumps(
            {k: v for k, v in report.items() if k not in {"pages", "source_blocks"}},
            indent=2,
        )
    )
