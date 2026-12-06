"""Docling OCR runs in a disposable worker process, away from the API and model."""

import json
import multiprocessing as mp
import os
import time
from pathlib import Path

from .inference import Cancelled


def _convert(pipe, path, artifacts, filename, device, threads, timeout):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    local_assets = (
        Path(artifacts).resolve()
        if artifacts
        else Path(path).resolve().parent / ".ocr-cache"
    )
    os.environ["EASYOCR_MODULE_PATH"] = str(local_assets / "EasyOcr")
    try:
        from io import BytesIO

        from docling.datamodel.accelerator_options import (
            AcceleratorDevice,
            AcceleratorOptions,
        )
        from docling.datamodel.base_models import DocumentStream, InputFormat
        from docling.datamodel.pipeline_options import (
            EasyOcrOptions,
            PdfPipelineOptions,
        )
        from docling.document_converter import (
            DocumentConverter,
            ImageFormatOption,
            PdfFormatOption,
        )

        options = PdfPipelineOptions()
        options.accelerator_options = AcceleratorOptions(
            device=AcceleratorDevice(device), num_threads=threads
        )
        if "queue_max_size" in PdfPipelineOptions.model_fields:
            options.queue_max_size = 2
        options.do_ocr = True
        options.ocr_options = EasyOcrOptions(
            download_enabled=False,
            model_storage_directory=str(local_assets / "EasyOcr"),
        )
        options.do_table_structure = True
        options.enable_remote_services = False
        if artifacts:
            options.artifacts_path = Path(artifacts)
        options.document_timeout = timeout
        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=options),
                InputFormat.IMAGE: ImageFormatOption(pipeline_options=options),
            }
        )
        result = converter.convert(
            DocumentStream(name=filename, stream=BytesIO(Path(path).read_bytes()))
        )
        document = result.document
        pages = {}
        blocks = []
        for item, _ in document.iterate_items():
            provenance = getattr(item, "prov", []) or []
            for prov in provenance:
                page = int(prov.page_no)
                if hasattr(item, "export_to_markdown"):
                    text = item.export_to_markdown(doc=document)
                else:
                    text = getattr(item, "text", "")
                if text:
                    pages.setdefault(page, []).append(text)
                    bbox = getattr(prov, "bbox", None)
                    region = None
                    if bbox is not None:
                        origin = str(getattr(bbox, "coord_origin", "TOPLEFT")).lower()
                        region = {
                            "left": str(bbox.l),
                            "top": str(bbox.t),
                            "right": str(bbox.r),
                            "bottom": str(bbox.b),
                            "units": "points",
                            "coordinate_system": "bottom_left"
                            if "bottom" in origin
                            else "top_left",
                        }
                    blocks.append({"page": page, "text": text, "bbox": region})
        pipe.send(
            {
                "pages": [
                    {"page": page, "text": "\n".join(parts)}
                    for page, parts in sorted(pages.items())
                ],
                "docling": document.export_to_dict(),
                "blocks": blocks,
                "confidence": json.loads(result.confidence.model_dump_json())
                if getattr(result, "confidence", None) is not None
                else None,
            }
        )
    except BaseException as exc:
        pipe.send({"error": str(exc)})
    finally:
        pipe.close()


def extract_pdf(
    path,
    artifacts=None,
    timeout=180,
    cancelled=lambda: False,
    filename="source.pdf",
    device="cpu",
    threads=2,
):
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    process = ctx.Process(
        target=_convert,
        args=(child, str(path), artifacts, filename, device, threads, timeout),
        daemon=True,
    )
    try:
        process.start()
    except BaseException:
        parent.close()
        child.close()
        raise
    child.close()
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cancelled():
                raise Cancelled("Document conversion cancelled")
            if parent.poll(0.2):
                result = parent.recv()
                if "error" in result:
                    raise RuntimeError(result["error"])
                if not result["pages"]:
                    raise ValueError("OCR found no usable page text")
                return result
            if not process.is_alive():
                raise RuntimeError("OCR worker exited without a result")
        raise TimeoutError("OCR exceeded its time budget")
    finally:
        process.join(timeout=2)
        if process.is_alive():
            process.terminate()
        process.join(timeout=3)
        if process.is_alive():
            process.kill()
            process.join(timeout=2)
        parent.close()
