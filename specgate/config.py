"""Configuration: defaults, env-var overrides, directory resolution."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

SPECGATE_DIR_NAME = ".specgate"
CLAUDE_SETTINGS_REL = Path(".claude") / "settings.json"

# Gate behaviour (env-overridable)
ESCALATION_THRESHOLD: int = int(os.environ.get("SPECGATE_ESCALATION", "5"))
HARNESS_TIMEOUT: int = int(os.environ.get("SPECGATE_TIMEOUT", "120"))

# Generation
BACKEND_TIMEOUT: int = int(os.environ.get("SPECGATE_BACKEND_TIMEOUT", "120"))


def find_specgate_dir(start: Optional[Path] = None) -> Optional[Path]:
    """Walk up from start to find the nearest .specgate/ directory."""
    root = Path(start or Path.cwd())
    for candidate in [root, *root.parents]:
        d = candidate / SPECGATE_DIR_NAME
        if d.is_dir():
            return d
    return None


def require_specgate_dir(start: Optional[Path] = None) -> Path:
    d = find_specgate_dir(start)
    if d is None:
        raise SystemExit(
            "error: .specgate/ not found in this directory or any parent.\n"
            "Run `specgate init` to set up this repo."
        )
    return d
