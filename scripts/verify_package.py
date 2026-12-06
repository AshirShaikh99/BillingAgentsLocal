"""Verify the distributable independently of the source checkout and Node tooling."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile


def verify(wheel):
    with tempfile.TemporaryDirectory(prefix="invoice-package-") as directory:
        root = Path(directory)
        with ZipFile(wheel) as archive:
            names = archive.namelist()
            assert "invoice_workspace/static/index.html" in names, (
                "Build the web UI first"
            )
            assert "invoice_workspace/migrations/002_operations.sql" in names
            assert any(n.endswith("entry_points.txt") for n in names)
            assert not any(n.startswith(("models/", ".workspace/")) for n in names)
            archive.extractall(root / "package")
        # Isolated Python ignores cwd and PYTHONPATH. Only the wheel is inserted;
        # runtime dependencies come from the current verification environment.
        program = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import invoice_workspace
assert Path(invoice_workspace.__file__).is_relative_to(sys.argv[1])
from fastapi.testclient import TestClient
from invoice_workspace.api import create_app
from invoice_workspace.cli import main
assert main(["init", sys.argv[2], "--json"]) == 0
with TestClient(create_app(sys.argv[2])) as client:
    page = client.get("/")
    assert page.status_code == 200 and '<div id="root">' in page.text
    assert client.get("/api/health").status_code == 200
    assert client.post("/api/demo").status_code == 201
print("Wheel verified: CLI, SQL migrations, web assets, API and worker startup")
"""
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                program,
                str(root / "package"),
                str(root / "workspace"),
            ],
            cwd=root,
            check=True,
            timeout=60,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    verify(parser.parse_args().wheel.resolve())
