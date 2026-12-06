"""Local format validation and explicit CSV schema; no heuristic financial parsing."""

import csv
import io
from itertools import islice
from pathlib import Path

from .models import Document

SUPPORTED = {".json", ".pdf", ".csv", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}


def validate_file(filename, content):
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError("Supported formats: PDF, PNG, JPEG, TIFF, WebP, CSV, JSON")
    if not content:
        raise ValueError("The file is empty")
    if len(content) > 20 * 1024 * 1024:
        raise ValueError("Files must be smaller than 20 MB")
    if suffix == ".pdf" and not content.startswith(b"%PDF-"):
        raise ValueError("This file does not have a PDF header")
    if suffix in IMAGES:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = 40_000_000
        try:
            with Image.open(io.BytesIO(content)) as image:
                if (
                    image.width * image.height > 40_000_000
                    or getattr(image, "n_frames", 1) > 100
                ):
                    raise ValueError("Image exceeds pixel or page budget")
                if image.format not in {"PNG", "JPEG", "TIFF", "WEBP"}:
                    raise ValueError("Unsupported image encoding")
                image.verify()
        except Exception as exc:
            raise ValueError(f"Invalid or oversized image: {exc}") from exc
    return suffix


def parse_csv(content):
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    rows = list(islice(reader, 501))
    if len(rows) > 500:
        raise ValueError("CSV exceeds 500 line items")
    if reader.fieldnames and len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError("CSV column names must be unique")
    required = {
        "kind",
        "number",
        "supplier",
        "order_number",
        "currency",
        "date",
        "description",
        "quantity",
    }
    if not rows or not required.issubset(rows[0]):
        raise ValueError("CSV requires columns: " + ", ".join(sorted(required)))
    if any(
        None in row or any(row.get(key) is None for key in required) for row in rows
    ):
        raise ValueError("CSV rows must agree with the declared columns")
    header_keys = ["kind", "number", "supplier", "order_number", "currency", "date"]
    base = {key: rows[0][key] for key in header_keys}
    if base["kind"] == "purchase_order" and any(
        not row.get("unit_price") for row in rows
    ):
        raise ValueError("Purchase-order CSV rows require unit_price")
    if base["kind"] not in {"purchase_order", "delivery"}:
        raise ValueError("CSV imports support purchase_order or delivery records")
    for row in rows:
        if any(row[key] != base[key] for key in header_keys):
            raise ValueError(
                "Each CSV must contain one document; repeated header fields must agree"
            )
    for key in ["total", "subtotal", "tax_total", "discount"]:
        field = "document_discount" if key == "discount" else key
        values = {r.get(field, "").strip() for r in rows if r.get(field, "").strip()}
        if len(values) > 1:
            raise ValueError(f"Conflicting CSV {field} values")
        if values:
            base[key] = next(iter(values))
    lines = []
    for row in rows:
        line = {
            k: row[k]
            for k in [
                "sku",
                "description",
                "quantity",
                "unit",
                "unit_price",
                "discount",
                "tax_rate",
                "tax_amount",
                "line_total",
            ]
            if row.get(k, "").strip()
        }
        line["page"] = 1
        line["raw"] = {k: v for k, v in row.items() if k is not None}
        line["evidence"] = ", ".join(
            f"{k}: {v}" for k, v in row.items() if k is not None
        )[:2000]
        lines.append(line)
    return Document.model_validate(
        {**base, "lines": lines, "original_text": text[:200000]}
    )


def read_approved_file(path, folder):
    import os
    import stat

    path = Path(path)
    folder = Path(folder)
    if folder.is_symlink():
        raise ValueError("The approved folder was replaced by a symbolic link")
    folder = folder.resolve()
    if path.parent.resolve() != folder or path.is_symlink():
        raise ValueError("File is outside the approved folder or is a symlink")
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 20 * 1024 * 1024:
            raise ValueError("File is not a regular document within the size limit")
        content = stream.read(20 * 1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
        if (info.st_size, info.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError(
                "The document changed while being read; wait until it settles"
            )
    if len(content) > 20 * 1024 * 1024:
        raise ValueError("File grew beyond the upload limit")
    return content
