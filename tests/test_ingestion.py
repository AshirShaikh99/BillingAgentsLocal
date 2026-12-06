import io

import pytest
from PIL import Image

from invoice_workspace.ingestion import parse_csv, validate_file
from invoice_workspace.services import WorkspaceService

CSV = b"kind,number,supplier,order_number,currency,date,sku,description,quantity,unit,unit_price,total\npurchase_order,P-1,Example,P-1,USD,2026-12-01,X,Part,2,each,50,100\n"


def test_csv_preserves_raw_and_normalized_values(tmp_path):
    data = parse_csv(CSV)
    assert str(data.lines[0].quantity) == "2"
    assert data.lines[0].raw["quantity"] == "2"
    service = WorkspaceService(tmp_path)
    service.ingest("order.csv", CSV)
    result = service.process()
    assert result["documents"][0]["state"] == "ready"
    assert result["documents"][0]["metadata"]["method"] == "structured_csv"


def test_csv_rejects_mixed_records_and_bad_numeric_fields():
    with pytest.raises(ValueError):
        parse_csv(CSV + CSV.splitlines()[1].replace(b"P-1", b"P-2") + b"\n")
    with pytest.raises(ValueError):
        parse_csv(CSV.replace(b",2,each", b",NaN,each"))


def test_images_are_validated_and_preserved_without_fabricated_ocr(tmp_path):
    image = Image.new("RGB", (20, 20), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    content = buffer.getvalue()
    assert validate_file("scan.png", content) == ".png"
    with pytest.raises(ValueError):
        validate_file("scan.png", b"not an image")
    service = WorkspaceService(tmp_path)
    ident = service.ingest("scan.png", content)
    result = service.process()
    assert (tmp_path / "originals" / ident).read_bytes() == content
    assert result["documents"][0]["state"] == "needs_input"
    assert "OCR" in result["documents"][0]["error"]


def test_delivery_csv_can_omit_prices_without_inventing_them():
    content = b"kind,number,supplier,order_number,currency,date,sku,description,quantity,unit\ndelivery,D-1,Example,P-1,USD,2026-12-01,X,Part,8,each\n"
    data = parse_csv(content)
    assert data.lines[0].unit_price is None
    assert data.total is None
