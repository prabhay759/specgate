"""Stable SHA-256 hash over a harness directory."""
from __future__ import annotations

import hashlib
from pathlib import Path


def compute(harness_dir: Path) -> str:
    """
    Hash every file in harness_dir deterministically.

    For each file, sorted by POSIX-style relative path:
      update(relative_path_as_bytes)
      update(file_bytes)

    Using POSIX paths keeps the hash identical on macOS, Linux, and WSL.
    Returns a 64-char hex string.
    """
    h = hashlib.sha256()
    harness_dir = Path(harness_dir)
    for path in sorted(harness_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(harness_dir).as_posix()
        h.update(rel.encode())
        h.update(path.read_bytes())
    return h.hexdigest()
