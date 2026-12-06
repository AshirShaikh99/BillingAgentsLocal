"""Explicit setup-only model download. Never invoked during document processing."""

import argparse
import json
from pathlib import Path

if __name__ == "__main__":
    from huggingface_hub import HfApi, snapshot_download

    parser = argparse.ArgumentParser()
    parser.add_argument("repository")
    parser.add_argument("--output", required=True)
    parser.add_argument("--revision", default="main")
    args = parser.parse_args()
    info = HfApi(token=False).model_info(
        args.repository, revision=args.revision, files_metadata=True
    )
    target = Path(args.output).resolve()
    target.mkdir(parents=True, exist_ok=True)
    revision = info.sha
    snapshot_download(
        args.repository,
        revision=revision,
        local_dir=str(target),
        token=False,
        allow_patterns=[
            "*.json",
            "*.safetensors",
            "tokenizer*",
            "*.model",
            "*.txt",
            "*.jinja",
            "*.jinja2",
            "README.md",
            "LICENSE*",
        ],
    )
    size = sum(
        p.stat().st_size
        for p in target.rglob("*")
        if p.is_file() and not p.is_symlink()
    )
    metadata = {
        "repository": args.repository,
        "revision": revision,
        "license": getattr(info.card_data, "license", "unknown"),
        "downloaded_bytes": size,
        "source": "https://huggingface.co/" + args.repository,
        "document_uploads": False,
    }
    (target / "download-manifest.json").write_text(json.dumps(metadata, indent=2))
    print(json.dumps(metadata, indent=2))
