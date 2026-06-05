"""
Thin Stop-hook entrypoint.

Configured in .claude/settings.json as:
  {"type": "command", "command": "specgate hook"}

This module does nothing except find .specgate/ and delegate to gate.run_from_stdin().
All logic lives in gate.py so `specgate check` and the hook share one code path.
"""
from __future__ import annotations

import sys
from pathlib import Path

from ..config import find_specgate_dir
from ..gate import HARNESS_TIMEOUT, run_from_stdin


def main() -> None:
    specgate_dir = find_specgate_dir()
    if specgate_dir is None:
        # No .specgate/ in this repo — not our concern, let the turn end.
        sys.exit(0)
    run_from_stdin(specgate_dir, timeout=HARNESS_TIMEOUT)


if __name__ == "__main__":
    main()
