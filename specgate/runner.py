"""Run pytest on harness checks and return per-criterion pass/fail."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path


def run_checks(
    criteria: list[dict],
    specgate_dir: Path,
    target_dir: Path,
    timeout: int = 120,
) -> dict[str, tuple[bool, str]]:
    """
    Run each criterion's pytest check. Returns {check_id: (passed, detail)}.

    Each criterion's "check" field is relative to specgate_dir, e.g.:
      "harness/test_ac1.py::test_bad_creds_401"

    Runs criteria sequentially; tracks remaining wall-clock budget across all.
    """
    results: dict[str, tuple[bool, str]] = {}
    remaining = float(timeout)

    for c in criteria:
        check = c.get("check", "")
        if not check:
            results[check] = (False, "No check path defined in manifest")
            continue

        abs_check = _resolve_check(check, specgate_dir)
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", abs_check,
                 "--tb=short", "-q", "--no-header"],
                capture_output=True,
                text=True,
                cwd=target_dir,
                timeout=remaining,
            )
        except subprocess.TimeoutExpired:
            raise TimeoutError(
                f"Harness budget exhausted ({timeout}s). "
                "Remaining criteria were not checked."
            )
        elapsed = time.monotonic() - t0
        remaining = max(1.0, remaining - elapsed)

        passed = proc.returncode == 0
        detail = ""
        if not passed:
            detail = (proc.stdout + proc.stderr).strip()
            # Trim long output to keep the reason readable
            if len(detail) > 2000:
                detail = detail[:2000] + "\n…[truncated]"
        results[check] = (passed, detail)

    return results


def _resolve_check(check: str, specgate_dir: Path) -> str:
    """Convert a manifest-relative check path to an absolute pytest node ID."""
    if "::" in check:
        path_part, test_name = check.rsplit("::", 1)
        abs_path = (specgate_dir / path_part).resolve()
        return f"{abs_path}::{test_name}"
    return str((specgate_dir / check).resolve())
