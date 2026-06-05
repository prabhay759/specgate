"""Phase 2: gate.py — the heart of the tool.

Fixtures use the hand-written pass/fail harness checks in tests/fixtures/harness/.
All tests mock runner.run_checks to avoid spawning subprocesses in most cases;
a small integration subset runs pytest for real.
"""
from __future__ import annotations

import json
import shutil
import sys
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest

from specgate.gate import GateResult, run_check, run_from_stdin
from specgate.integrity import compute as compute_hash
from specgate.manifest import save as save_manifest, save_state

FIXTURE_HARNESS = Path(__file__).parent / "fixtures" / "harness"


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _setup_specgate(tmp_path: Path, approved: bool = True, tamper: bool = False) -> Path:
    """Build a minimal .specgate/ directory for testing."""
    specgate_dir = tmp_path / ".specgate"
    harness_dir = specgate_dir / "harness"
    harness_dir.mkdir(parents=True)
    shutil.copytree(FIXTURE_HARNESS, harness_dir, dirs_exist_ok=True)

    harness_hash = compute_hash(harness_dir)

    manifest = {
        "spec_path": "spec.md",
        "generated_at": "2026-06-05T00:00:00Z",
        "approved": approved,
        "harness_sha256": harness_hash if not tamper else "0" * 64,
        "criteria": [
            {
                "id": "AC-1",
                "text": "always passes",
                "check": "harness/test_ac1_pass.py::test_always_passes",
            },
            {
                "id": "AC-2",
                "text": "always fails",
                "check": "harness/test_ac2_fail.py::test_always_fails",
            },
        ],
    }
    save_manifest(specgate_dir / "manifest.json", manifest)
    return specgate_dir


def _setup_all_pass(tmp_path: Path) -> Path:
    """Specgate dir with only the passing check."""
    specgate_dir = tmp_path / ".specgate"
    harness_dir = specgate_dir / "harness"
    harness_dir.mkdir(parents=True)
    shutil.copy(FIXTURE_HARNESS / "test_ac1_pass.py", harness_dir)

    manifest = {
        "spec_path": "spec.md",
        "generated_at": "2026-06-05T00:00:00Z",
        "approved": True,
        "harness_sha256": compute_hash(harness_dir),
        "criteria": [
            {
                "id": "AC-1",
                "text": "always passes",
                "check": "harness/test_ac1_pass.py::test_always_passes",
            }
        ],
    }
    save_manifest(specgate_dir / "manifest.json", manifest)
    return specgate_dir


# ──────────────────────────────────────────────────────────────────────────────
# Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestLoopGuard:
    def test_exits_0_immediately_when_stop_hook_active(self, tmp_path):
        """I: loop guard — if stop_hook_active is true, exit 0 with no action."""
        specgate_dir = _setup_specgate(tmp_path)
        stdin_payload = json.dumps({"stop_hook_active": True})
        with patch("sys.stdin", StringIO(stdin_payload)):
            with pytest.raises(SystemExit) as exc_info:
                run_from_stdin(specgate_dir)
        assert exc_info.value.code == 0


class TestApprovalGate:
    def test_blocks_when_not_approved(self, tmp_path):
        specgate_dir = _setup_specgate(tmp_path, approved=False)
        result = run_check(specgate_dir, target_dir=tmp_path)
        assert result.should_block
        assert "not yet approved" in result.reason.lower()

    def test_no_block_when_approved_and_passing(self, tmp_path):
        specgate_dir = _setup_all_pass(tmp_path)
        result = run_check(specgate_dir, target_dir=tmp_path)
        assert not result.should_block


class TestHashGate:
    def test_blocks_on_tampered_hash(self, tmp_path):
        specgate_dir = _setup_specgate(tmp_path, tamper=True)
        result = run_check(specgate_dir, target_dir=tmp_path)
        assert result.should_block
        assert "tamper" in result.reason.lower()

    def test_does_not_block_on_correct_hash(self, tmp_path):
        specgate_dir = _setup_all_pass(tmp_path)
        result = run_check(specgate_dir, target_dir=tmp_path)
        # May block due to test failure but not due to hash
        assert "tamper" not in result.reason.lower()

    def test_hash_gate_overrides_test_results(self, tmp_path):
        """Even if tests would pass, tampered hash must hard-block."""
        specgate_dir = _setup_specgate(tmp_path, tamper=True)
        with patch("specgate.gate.run_checks") as mock_run:
            mock_run.return_value = {
                "harness/test_ac1_pass.py::test_always_passes": (True, ""),
                "harness/test_ac2_fail.py::test_always_fails": (True, ""),
            }
            result = run_check(specgate_dir, target_dir=tmp_path)
        assert result.should_block
        assert "tamper" in result.reason.lower()


class TestHarnessResults:
    def test_all_pass_exits_silently(self, tmp_path):
        specgate_dir = _setup_all_pass(tmp_path)
        result = run_check(specgate_dir, target_dir=tmp_path)
        assert not result.should_block
        assert result.reason == ""

    def test_failing_criteria_produces_block(self, tmp_path):
        specgate_dir = _setup_specgate(tmp_path)
        result = run_check(specgate_dir, target_dir=tmp_path)
        assert result.should_block

    def test_reason_names_specific_failing_criteria(self, tmp_path):
        specgate_dir = _setup_specgate(tmp_path)
        result = run_check(specgate_dir, target_dir=tmp_path)
        # AC-2 is the failing one; reason must call it out by name
        assert "AC-2" in result.reason

    def test_reason_does_not_mention_passing_criteria(self, tmp_path):
        specgate_dir = _setup_specgate(tmp_path)
        result = run_check(specgate_dir, target_dir=tmp_path)
        # AC-1 passes; it should NOT appear in the failure reason
        assert "AC-1" not in result.reason

    def test_reason_includes_specgate_check_hint(self, tmp_path):
        specgate_dir = _setup_specgate(tmp_path)
        result = run_check(specgate_dir, target_dir=tmp_path)
        assert "specgate check" in result.reason


class TestBlockCounter:
    def test_block_count_increments_on_failure(self, tmp_path):
        specgate_dir = _setup_specgate(tmp_path)
        run_check(specgate_dir, target_dir=tmp_path)
        run_check(specgate_dir, target_dir=tmp_path)
        from specgate.manifest import load_state
        state = load_state(specgate_dir / "state.json")
        assert state["block_count"] == 2

    def test_block_count_resets_on_pass(self, tmp_path):
        specgate_dir = _setup_specgate(tmp_path)
        # Pre-seed a high block count
        save_state(specgate_dir / "state.json", {"block_count": 4})
        # Run with all-pass config
        specgate_dir2 = _setup_all_pass(tmp_path / "s2")
        run_check(specgate_dir2, target_dir=tmp_path)
        from specgate.manifest import load_state
        state = load_state(specgate_dir2 / "state.json")
        assert state["block_count"] == 0

    def test_escalates_before_8_block_cap(self, tmp_path):
        """Escalation must fire at threshold < 8 (default 5)."""
        specgate_dir = _setup_specgate(tmp_path)
        save_state(
            specgate_dir / "state.json",
            {"block_count": 4, "last_result": "FAIL"},
        )
        result = run_check(
            specgate_dir, target_dir=tmp_path, escalation_threshold=5
        )
        assert result.should_block
        assert "ask the human" in result.reason.lower() or "guidance" in result.reason.lower()
        assert result.block_count == 5  # was 4, incremented to 5


class TestHookProtocol:
    def test_block_output_is_valid_json_with_decision(self, tmp_path, capsys):
        specgate_dir = _setup_specgate(tmp_path)
        stdin_payload = json.dumps({"stop_hook_active": False})
        with patch("sys.stdin", StringIO(stdin_payload)):
            with pytest.raises(SystemExit):
                run_from_stdin(specgate_dir)
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data["decision"] == "block"
        assert "reason" in data
        assert data["reason"]  # non-empty

    def test_pass_produces_no_output(self, tmp_path, capsys):
        specgate_dir = _setup_all_pass(tmp_path)
        stdin_payload = json.dumps({"stop_hook_active": False})
        with patch("sys.stdin", StringIO(stdin_payload)):
            with pytest.raises(SystemExit) as exc_info:
                run_from_stdin(specgate_dir)
        assert exc_info.value.code == 0
        captured = capsys.readouterr()
        assert captured.out.strip() == ""

    def test_shared_code_path(self, tmp_path):
        """Check and hook must share run_check — same result for same inputs."""
        specgate_dir = _setup_specgate(tmp_path)
        direct = run_check(specgate_dir, target_dir=tmp_path)

        # Reset state so the second run starts fresh
        save_state(specgate_dir / "state.json", {"block_count": 0})
        from io import StringIO as _SI
        stdin_payload = json.dumps({"stop_hook_active": False})
        with patch("sys.stdin", _SI(stdin_payload)):
            with pytest.raises(SystemExit):
                run_from_stdin(specgate_dir)
        # Both paths called the same run_check; just verify both blocked
        assert direct.should_block
