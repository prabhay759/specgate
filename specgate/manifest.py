"""Read, write, and validate .specgate/manifest.json and state.json."""
from __future__ import annotations

import json
from pathlib import Path

_MANIFEST_REQUIRED = {"spec_path", "generated_at", "approved", "criteria"}


def load(manifest_path: Path) -> dict:
    if not manifest_path.exists():
        raise SystemExit(
            f"error: manifest.json not found at {manifest_path}\n"
            "Run `specgate generate <spec.md>` first."
        )
    try:
        data = json.loads(manifest_path.read_text())
    except json.JSONDecodeError as exc:
        raise SystemExit(f"error: manifest.json is malformed: {exc}")
    missing = _MANIFEST_REQUIRED - set(data.keys())
    if missing:
        raise SystemExit(f"error: manifest.json missing required fields: {sorted(missing)}")
    return data


def save(manifest_path: Path, data: dict) -> None:
    manifest_path.write_text(json.dumps(data, indent=2))


def load_state(state_path: Path) -> dict:
    if not state_path.exists():
        return {"block_count": 0, "last_result": None, "last_run": None}
    try:
        return json.loads(state_path.read_text())
    except (json.JSONDecodeError, OSError):
        return {"block_count": 0, "last_result": None, "last_run": None}


def save_state(state_path: Path, state: dict) -> None:
    state_path.write_text(json.dumps(state, indent=2))
