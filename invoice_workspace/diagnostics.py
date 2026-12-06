"""Offline setup inventory. Estimates and actual measurements are deliberately distinct."""

import importlib.util
import json
import platform
import shutil
import sys
from pathlib import Path


def local_model_manifest(settings):
    root = (
        Path(settings.model).expanduser()
        if settings.backend == "mlx" and settings.model
        else None
    )
    files = []
    if root and root.is_dir():
        files = [p for p in root.rglob("*") if p.is_file() and not p.is_symlink()]
    license_files = [
        p for p in files if p.name.lower().startswith(("license", "copying"))
    ]
    license_name = "Not supplied; inspect the selected model license before use"
    card = root / "README.md" if root else None
    if card and card.is_file():
        for line in card.read_text(errors="replace")[:8000].splitlines():
            if line.startswith("license:"):
                license_name = line.split(":", 1)[1].strip()
                break
    size = sum(p.stat().st_size for p in files)
    manifest = {}
    if root and (root / "download-manifest.json").is_file():
        try:
            manifest = json.loads((root / "download-manifest.json").read_text())
        except (ValueError, OSError):
            manifest = {}
    return {
        "backend": settings.backend,
        "model": settings.model,
        "repository": manifest.get("repository"),
        "revision": manifest.get("revision"),
        "local_directory_exists": bool(root and root.is_dir()),
        "download_size_bytes": size if files else None,
        "download_size_status": "Measured local files"
        if files
        else "Unknown until a model is selected or local server metadata is supplied",
        "license": license_name,
        "license_files": [str(p.relative_to(root)) for p in license_files],
        "resource_estimate": {
            "label": "Unvalidated planning estimate, not a tested hardware claim",
            "weights_on_disk_bytes": size or None,
            "working_memory": "Model weights plus KV cache, runtime, OCR and OS overhead. Benchmark the chosen model and context before assuming hardware fit.",
        },
    }


def diagnose(store, settings):
    root = store.root
    packages = {
        p: importlib.util.find_spec(p) is not None
        for p in [
            "fastapi",
            "langgraph",
            "sklearn",
            "pypdf",
            "PIL",
            "docling",
            "mlx_lm",
            "faster_whisper",
        ]
    }
    model = local_model_manifest(settings)
    ocr_assets = bool(settings.ocr_artifacts and Path(settings.ocr_artifacts).is_dir())
    # A folder existing is necessary, not proof all required model assets are present.
    offline = {
        "structured_processing": True,
        "ocr_assets_directory": ocr_assets,
        "ocr_runtime_installed": packages["docling"],
        "inference_assets": model["local_directory_exists"]
        if settings.backend == "mlx"
        else False,
        "local_endpoint": "Not probed; use provider benchmark to validate the loaded local server"
        if settings.backend == "llama_cpp"
        else None,
        "verified_model_offline_run": False,
        "note": "Run the network-disabled integration test for core operations and a real-model benchmark with egress disabled for model readiness.",
    }
    manifest = Path(__file__).with_name("verification.json")
    tested = json.loads(manifest.read_text()) if manifest.exists() else []
    return {
        "workspace": str(root),
        "python": sys.version,
        "platform": platform.platform(),
        "disk_free_bytes": shutil.disk_usage(root).free,
        "dependencies": packages,
        "core_ready": all(
            packages[p] for p in ["fastapi", "langgraph", "sklearn", "pypdf", "PIL"]
        ),
        "model": model,
        "required_downloads": [
            {
                "component": "OCR",
                "required": settings.ocr,
                "installed": packages["docling"],
                "assets_directory": settings.ocr_artifacts,
                "size": "Unknown; depends on selected OCR/layout assets",
                "license": "See individual Docling, layout and OCR model licenses",
            },
            {
                "component": "Local LLM",
                "required": settings.backend != "none",
                "details": model,
            },
        ],
        "offline_readiness": offline,
        "tested_configurations": tested,
        "storage_encrypted_by_application": False,
        "default_telemetry": False,
        "default_external_uploads": False,
        "workflow_mode": settings.mode,
    }
