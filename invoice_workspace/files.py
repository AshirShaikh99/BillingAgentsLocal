"""Atomic writes for small application-owned configuration files."""

import os
import tempfile
from pathlib import Path


def atomic_write_text(path, content):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Managed configuration files must not be symbolic links")
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}-", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
