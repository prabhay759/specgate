"""Tests for run.py — hash verification, pass/fail, rubric mock, I3 invariant."""
from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from specgate.compile import compile_eval
from specgate.freeze import freeze
from specgate.models import EvalSpec, Report
from specgate.run import _verify_hash, run_eval

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _load_spec() -> EvalSpec:
    raw = json.loads((FIXTURE_DIR / "password_reset_criteria.json").read_text())
    return EvalSpec.from_dict(raw)


def _build_frozen_eval(tmp_path: Path) -> tuple[Path, Path]:
    """Compile + freeze; return (lock_path, eval_dir)."""
    spec = _load_spec()
    eval_dir = tmp_path / "eval"
    compile_eval(spec, eval_dir)
    lock_path = freeze(eval_dir)
    return lock_path, eval_dir


def _make_passing_target(tmp_path: Path) -> Path:
    """Create a fake target repo with a trivially-passing test fixture."""
    target = tmp_path / "target_repo"
    target.mkdir()
    (target / "app.py").write_text("# placeholder app\n")
    return target


# Deterministic test helper: a test that always passes
_PASSING_TEST_BODY = 'def test_always_passes():\n    assert True\n'
_FAILING_TEST_BODY = 'def test_always_fails():\n    assert False, "forced failure"\n'


def _make_eval_with_simple_tests(tmp_path: Path, pass_: bool = True) -> tuple[Path, Path]:
    """Build an eval whose deterministic tests either always pass or always fail."""
    spec = _load_spec()
    # Replace all deterministic test bodies with trivial ones
    for c in spec.criteria:
        if c.kind == "deterministic" and c.test:
            c.test.body = _PASSING_TEST_BODY if pass_ else _FAILING_TEST_BODY
    eval_dir = tmp_path / "eval"
    compile_eval(spec, eval_dir)
    # Unfreeze criteria.json so freeze can write it (it may be read-only from prior runs)
    lock_path = freeze(eval_dir)
    return lock_path, eval_dir


class TestVerifyHash:
    def test_valid_hash_does_not_raise(self, tmp_path):
        lock_path, eval_dir = _build_frozen_eval(tmp_path)
        lock_data = json.loads(lock_path.read_text())
        _verify_hash(eval_dir, lock_data)  # should not raise

    def test_tampered_hash_raises(self, tmp_path):
        lock_path, eval_dir = _build_frozen_eval(tmp_path)
        lock_data = json.loads(lock_path.read_text())
        lock_data["content_hash"] = "sha256:0000000000000000000000000000000000000000000000000000000000000000"
        with pytest.raises(SystemExit, match="integrity check FAILED"):
            _verify_hash(eval_dir, lock_data)


class TestRunEval:
    def test_passing_deterministic_returns_hard_gate_true(self, tmp_path):
        lock_path, _ = _make_eval_with_simple_tests(tmp_path, pass_=True)
        target = _make_passing_target(tmp_path)
        # Rubric calls will fail without API key — mock them away
        with patch("specgate.run._run_rubric") as mock_rubric:
            from specgate.models import RubricResult
            mock_rubric.return_value = RubricResult(
                id="C-003", score=4, threshold=4, passed=True, detail="mocked"
            )
            report = run_eval(lock_path, target)
        assert isinstance(report, Report)
        assert report.hard_gate_pass is True

    def test_failing_deterministic_sets_hard_gate_false(self, tmp_path):
        lock_path, _ = _make_eval_with_simple_tests(tmp_path, pass_=False)
        target = _make_passing_target(tmp_path)
        with patch("specgate.run._run_rubric") as mock_rubric:
            from specgate.models import RubricResult
            mock_rubric.return_value = RubricResult(
                id="C-003", score=5, threshold=4, passed=True, detail="mocked"
            )
            report = run_eval(lock_path, target)
        assert report.hard_gate_pass is False

    def test_failing_rubric_alone_does_not_flip_hard_gate(self, tmp_path):
        """I3: rubric failure must not affect hard_gate_pass."""
        lock_path, _ = _make_eval_with_simple_tests(tmp_path, pass_=True)
        target = _make_passing_target(tmp_path)
        with patch("specgate.run._run_rubric") as mock_rubric:
            from specgate.models import RubricResult
            # Rubric fails (score below threshold)
            mock_rubric.return_value = RubricResult(
                id="C-003", score=1, threshold=4, passed=False, detail="mocked fail"
            )
            report = run_eval(lock_path, target)
        # hard_gate_pass is determined ONLY by deterministic criteria
        assert report.hard_gate_pass is True
        # But rubric result shows the failure
        assert any(not r.passed for r in report.rubric)

    def test_tampered_eval_refuses_to_grade(self, tmp_path):
        lock_path, eval_dir = _build_frozen_eval(tmp_path)
        # Force-write criteria.json (bypass read-only)
        criteria_file = eval_dir / "criteria.json"
        original_mode = os.stat(criteria_file).st_mode
        os.chmod(criteria_file, stat.S_IRUSR | stat.S_IWUSR)
        raw = json.loads(criteria_file.read_text())
        raw["criteria"][0]["statement"] = "Tampered statement."
        criteria_file.write_text(json.dumps(raw))
        os.chmod(criteria_file, original_mode)

        target = _make_passing_target(tmp_path)
        with pytest.raises(SystemExit, match="integrity check FAILED"):
            run_eval(lock_path, target)

    def test_report_has_two_separate_streams(self, tmp_path):
        """I3: deterministic and rubric results are separate lists in Report."""
        lock_path, _ = _make_eval_with_simple_tests(tmp_path, pass_=True)
        target = _make_passing_target(tmp_path)
        with patch("specgate.run._run_rubric") as mock_rubric:
            from specgate.models import RubricResult
            mock_rubric.return_value = RubricResult(
                id="C-003", score=4, threshold=4, passed=True, detail="ok"
            )
            report = run_eval(lock_path, target)
        assert isinstance(report.deterministic, list)
        assert isinstance(report.rubric, list)
        # Never merged
        assert not any(hasattr(r, "score") for r in report.deterministic)
        assert not any(hasattr(r, "passed") and not hasattr(r, "score") for r in report.rubric)
