"""
Gate logic: shared by `specgate check` (CLI) and the Stop hook.

Public surface:
  run_check(specgate_dir)  -> GateResult
  run_from_stdin(specgate_dir)  -> (calls sys.exit)
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .config import ESCALATION_THRESHOLD, HARNESS_TIMEOUT
from .integrity import compute as compute_hash
from .manifest import load as load_manifest, load_state, save_state
from .runner import run_checks


@dataclass
class CriterionStatus:
    id: str
    text: str
    check: str
    passed: bool
    detail: str = ""


@dataclass
class GateResult:
    should_block: bool
    reason: str
    statuses: list[CriterionStatus] = field(default_factory=list)
    block_count: int = 0

    @property
    def all_pass(self) -> bool:
        return not self.should_block


def run_check(
    specgate_dir: Path,
    target_dir: Optional[Path] = None,
    timeout: int = HARNESS_TIMEOUT,
    escalation_threshold: int = ESCALATION_THRESHOLD,
) -> GateResult:
    """
    Full gate evaluation.  Never calls sys.exit — always returns a GateResult.
    State is updated on disk as a side effect.
    """
    specgate_dir = Path(specgate_dir)
    if target_dir is None:
        target_dir = specgate_dir.parent

    manifest_path = specgate_dir / "manifest.json"
    state_path = specgate_dir / "state.json"
    harness_dir = specgate_dir / "harness"

    manifest = load_manifest(manifest_path)

    # ── 1. Approval gate ──────────────────────────────────────────────────
    if not manifest.get("approved"):
        return GateResult(
            should_block=True,
            reason=(
                "Harness not yet approved. "
                "A human must review the criteria and run `specgate freeze` "
                "before implementation begins. Stopping."
            ),
        )

    # ── 2. Hash gate ──────────────────────────────────────────────────────
    if not harness_dir.exists():
        return GateResult(
            should_block=True,
            reason=(
                ".specgate/harness/ is missing. The eval has been corrupted. "
                "Restore from git or run `specgate generate` again."
            ),
        )

    current_hash = compute_hash(harness_dir)
    expected_hash = manifest.get("harness_sha256", "")
    if current_hash != expected_hash:
        return GateResult(
            should_block=True,
            reason=(
                "HARD BLOCK: .specgate/harness/ has been tampered with.\n"
                f"  Expected SHA-256: {expected_hash[:16]}…\n"
                f"  Current SHA-256:  {current_hash[:16]}…\n"
                "Restore the harness to its frozen state (git checkout .specgate/harness). "
                "Never modify the harness — it is the definition of done."
            ),
        )

    # ── 3. Run harness ────────────────────────────────────────────────────
    try:
        check_results = run_checks(
            manifest["criteria"], specgate_dir, target_dir, timeout=timeout
        )
    except TimeoutError as exc:
        return GateResult(
            should_block=True,
            reason=(
                f"Harness timed out: {exc}\n"
                "This may be a flaky or hanging test. "
                "Ask the human before making further changes."
            ),
        )

    statuses: list[CriterionStatus] = []
    failing: list[CriterionStatus] = []

    for c in manifest["criteria"]:
        check = c.get("check", "")
        passed, detail = check_results.get(check, (False, "Not executed"))
        cs = CriterionStatus(
            id=c["id"], text=c["text"], check=check, passed=passed, detail=detail
        )
        statuses.append(cs)
        if not passed:
            failing.append(cs)

    # ── 4. Update state ───────────────────────────────────────────────────
    state = load_state(state_path)
    now = datetime.now(timezone.utc).isoformat()

    if not failing:
        state["block_count"] = 0
        state["last_result"] = "PASS"
        state["last_run"] = now
        save_state(state_path, state)
        return GateResult(should_block=False, reason="", statuses=statuses, block_count=0)

    state["block_count"] = state.get("block_count", 0) + 1
    state["last_result"] = "FAIL"
    state["last_run"] = now
    save_state(state_path, state)
    block_count = state["block_count"]

    # ── 5. Build reason ───────────────────────────────────────────────────
    failing_lines = "\n".join(
        f"  • {cs.id}: {cs.text}" + (f"\n    └─ {cs.detail.splitlines()[0]}" if cs.detail else "")
        for cs in failing
    )

    if block_count >= escalation_threshold:
        reason = (
            f"Acceptance criteria still failing after {block_count} consecutive attempts.\n\n"
            f"{failing_lines}\n\n"
            "Do NOT make further implementation changes. "
            "Summarize what you have tried and observed, then ask the human for guidance."
        )
    else:
        reason = (
            f"The following acceptance criteria are not yet satisfied "
            f"(attempt {block_count} of {escalation_threshold} before escalation):\n\n"
            f"{failing_lines}\n\n"
            "Run `specgate check` to reproduce locally."
        )

    return GateResult(
        should_block=True, reason=reason, statuses=statuses, block_count=block_count
    )


def run_from_stdin(specgate_dir: Path, timeout: int = HARNESS_TIMEOUT) -> None:
    """
    Stop-hook entrypoint: reads JSON from stdin, runs gate, writes decision to stdout.

    Decision protocol (exit code is always 0):
      block  → print {"decision": "block", "reason": "..."}
      pass   → print nothing
    """
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        data = {}

    # Loop guard — the agent is already in forced-continuation; don't re-block.
    if data.get("stop_hook_active"):
        sys.exit(0)

    result = run_check(specgate_dir, timeout=timeout)

    if result.should_block:
        print(json.dumps({"decision": "block", "reason": result.reason}))

    sys.exit(0)
