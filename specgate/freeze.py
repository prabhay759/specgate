"""Freeze an eval/ directory: hash criteria, write eval.lock, make eval/ read-only."""
from __future__ import annotations

import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path

from .models import Criterion, EvalSpec


def freeze(eval_dir: Path) -> Path:
    """
    Freeze eval_dir. Returns path to the written eval.lock.

    Steps:
    1. Verify eval_dir looks like a compiled eval.
    2. Refuse if eval.lock already exists.
    3. Re-read test bodies from eval/tests/ files (captures human edits).
    4. Update eval/criteria.json with synced test bodies.
    5. Compute SHA-256 over normalised criteria.
    6. Write eval.lock next to eval_dir.
    7. Make eval_dir and its contents read-only.
    """
    eval_dir = Path(eval_dir).resolve()
    criteria_file = eval_dir / "criteria.json"
    if not criteria_file.exists():
        raise SystemExit(
            f"error: {eval_dir}/criteria.json not found — "
            "run 'specgate compile' first"
        )

    lock_path = eval_dir.parent / "eval.lock"
    if lock_path.exists():
        raise SystemExit(
            f"error: eval.lock already exists at {lock_path}. "
            "Cannot re-freeze an already-frozen eval."
        )

    raw = json.loads(criteria_file.read_text())
    spec = EvalSpec.from_dict(raw)

    # Sync test bodies from the actual files on disk (human may have edited them)
    for c in spec.criteria:
        if c.kind == "deterministic" and c.test:
            test_file = eval_dir / "tests" / c.test.path
            if test_file.exists():
                c.test.body = test_file.read_text()

    # Persist the synced criteria back so the hash is over the current state
    criteria_file.write_text(json.dumps(spec.to_dict(), indent=2, ensure_ascii=False))

    content_hash = spec.compute_hash()

    lock_data = {
        "eval_dir": eval_dir.name,
        "ticket_ref": spec.ticket_ref,
        "model": spec.model,
        "derived_at": spec.created_at,
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "content_hash": content_hash,
    }
    lock_path.write_text(json.dumps(lock_data, indent=2))

    _make_readonly(eval_dir)
    return lock_path


def _make_readonly(path: Path) -> None:
    """Recursively remove write permissions from path."""
    ro_file = stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH
    ro_dir = ro_file | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    for root, dirs, files in os.walk(path):
        for name in files:
            try:
                os.chmod(os.path.join(root, name), ro_file)
            except OSError:
                pass
        for name in dirs:
            try:
                os.chmod(os.path.join(root, name), ro_dir)
            except OSError:
                pass
    try:
        os.chmod(path, ro_dir)
    except OSError:
        pass


def load_lock(lock_path: Path) -> dict:
    """Load and validate an eval.lock file."""
    lock_path = Path(lock_path)
    if not lock_path.exists():
        raise SystemExit(f"error: eval.lock not found at {lock_path}")
    data = json.loads(lock_path.read_text())
    for key in ("eval_dir", "ticket_ref", "content_hash"):
        if key not in data:
            raise SystemExit(f"error: eval.lock is malformed — missing field '{key}'")
    return data
