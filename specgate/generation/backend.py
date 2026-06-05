"""
Generation backend: shell out to `claude -p <prompt>` (headless/print mode).

This reuses the user's existing Claude Code auth — no API key needed.
Abstract behind run_claude() so a future backend can swap this out.
"""
from __future__ import annotations

import subprocess
from typing import Optional

from ..config import BACKEND_TIMEOUT


def run_claude(
    prompt: str,
    timeout: int = BACKEND_TIMEOUT,
    extra_args: Optional[list[str]] = None,
) -> str:
    """
    Run `claude -p <prompt>` and return stdout stripped.

    Raises:
      RuntimeError  if the claude CLI is missing or exits non-zero
      TimeoutError  if the CLI doesn't respond within timeout seconds
    """
    cmd = ["claude", "-p", prompt] + (extra_args or [])
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        raise RuntimeError(
            "The `claude` CLI is not installed or not in PATH.\n"
            "Install Claude Code (https://claude.ai/code) to use specgate generate."
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError(
            f"`claude -p` did not respond within {timeout}s. "
            "Check your network connection or increase SPECGATE_BACKEND_TIMEOUT."
        )
    if result.returncode != 0:
        err = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            f"`claude -p` exited with code {result.returncode}:\n{err}"
        )
    return result.stdout.strip()
