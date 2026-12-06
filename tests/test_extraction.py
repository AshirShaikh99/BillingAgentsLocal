import json

from invoice_workspace.config import Settings
from invoice_workspace.demo import samples
from invoice_workspace.engine import process_one
from invoice_workspace.store import Store
from invoice_workspace.workflow import Workflow


def text_pdf(text):
    # A tiny standards-compliant PDF text fixture, with byte-accurate xref offsets.
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 11 Tf 40 700 Td ({escaped}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length "
        + str(len(stream)).encode()
        + b" >>\nstream\n"
        + stream
        + b"\nendstream",
    ]
    pdf = b"%PDF-1.4\n"
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets[1:]:
        pdf += f"{offset:010d} 00000 n \n".encode()
    pdf += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return pdf


class ExtractionModel:
    def __init__(self, invalid=False):
        self.invalid = invalid

    def generate(self, messages, **kwargs):
        data = json.loads(next(samples())[1])
        data["total_evidence"] = "Total 5000"
        data["lines"] = [
            {
                "sku": "X",
                "description": "Desk",
                "quantity": "10",
                "unit_price": "500",
                "page": 1,
                "evidence": "Invented quote" if self.invalid else "Desk 10 500",
            }
        ]
        return json.dumps(data), {}


def test_real_pdf_text_extraction_and_quote_verification(tmp_path):
    store = Store(tmp_path)
    store.enqueue(
        "invoice.pdf",
        text_pdf("Northstar Supply Co. INV-1042 PO-2088 USD X Desk 10 500 Total 5000"),
    )
    settings = Settings(backend="llama_cpp")
    workflow = Workflow(store, settings, ExtractionModel())
    assert process_one(store, workflow, settings)
    doc = store.documents()[0]
    assert doc["state"] == "ready"
    assert doc["metadata"]["method"] == "pdf_text"
    assert doc["data"]["lines"][0]["evidence"] == "Desk 10 500"
    assert not doc["metadata"]["human_verified"]
    workflow.close()


def test_invented_extraction_quote_is_held_for_correction(tmp_path):
    store = Store(tmp_path)
    store.enqueue(
        "invoice.pdf",
        text_pdf("Northstar Supply Co. INV-1042 PO-2088 USD X Desk 10 500 Total 5000"),
    )
    settings = Settings(backend="llama_cpp")
    workflow = Workflow(store, settings, ExtractionModel(invalid=True))
    process_one(store, workflow, settings)
    assert store.documents()[0]["state"] == "needs_input"
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM cases").fetchone()[0] == 0
    workflow.close()
