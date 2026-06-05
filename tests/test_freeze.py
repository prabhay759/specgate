"""Tests for freeze.py — hash correctness, idempotency guard, read-only enforcement."""
import json
import os
import stat
from pathlib import Path

import pytest

from specgate.compile import compile_eval
from specgate.freeze import freeze, load_lock
from specgate.models import EvalSpec

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _load_spec() -> EvalSpec:
    raw = json.loads((FIXTURE_DIR / "password_reset_criteria.json").read_text())
    return EvalSpec.from_dict(raw)


def _setup_compiled_eval(tmp_path: Path) -> tuple[EvalSpec, Path]:
    spec = _load_spec()
    eval_dir = tmp_path / "eval"
    compile_eval(spec, eval_dir)
    return spec, eval_dir


class TestFreeze:
    def test_freeze_writes_lock(self, tmp_path):
        _, eval_dir = _setup_compiled_eval(tmp_path)
        lock_path = freeze(eval_dir)
        assert lock_path.exists()
        assert lock_path.name == "eval.lock"
        assert lock_path.parent == tmp_path

    def test_lock_contains_required_fields(self, tmp_path):
        _, eval_dir = _setup_compiled_eval(tmp_path)
        freeze(eval_dir)
        lock_path = tmp_path / "eval.lock"
        data = json.loads(lock_path.read_text())
        for field in ("eval_dir", "ticket_ref", "content_hash", "frozen_at"):
            assert field in data, f"Missing field: {field}"

    def test_content_hash_starts_with_sha256(self, tmp_path):
        _, eval_dir = _setup_compiled_eval(tmp_path)
        freeze(eval_dir)
        data = json.loads((tmp_path / "eval.lock").read_text())
        assert data["content_hash"].startswith("sha256:")

    def test_freeze_twice_raises(self, tmp_path):
        _, eval_dir = _setup_compiled_eval(tmp_path)
        freeze(eval_dir)
        with pytest.raises(SystemExit, match="already exists"):
            freeze(eval_dir)

    def test_eval_dir_becomes_readonly(self, tmp_path):
        _, eval_dir = _setup_compiled_eval(tmp_path)
        freeze(eval_dir)
        criteria_file = eval_dir / "criteria.json"
        # File should be readable
        assert criteria_file.read_text()
        # File should not be writable
        mode = os.stat(criteria_file).st_mode
        assert not (mode & stat.S_IWUSR), "criteria.json should be read-only after freeze"

    def test_hash_changes_when_test_body_edited_before_freeze(self, tmp_path):
        """Hash covers test bodies — human edits to test files are captured."""
        spec, eval_dir = _setup_compiled_eval(tmp_path)
        # Edit a test file before freezing
        det = [c for c in spec.criteria if c.kind == "deterministic"][0]
        test_file = eval_dir / "tests" / det.test.path
        original = test_file.read_text()
        test_file.write_text(original + "\n# human edit\n")

        lock_path = freeze(eval_dir)
        data = json.loads(lock_path.read_text())
        frozen_hash = data["content_hash"]

        # Re-derive a hash from the original (unedited) criteria
        spec_original = _load_spec()
        original_hash = spec_original.compute_hash()
        assert frozen_hash != original_hash

    def test_load_lock_returns_dict(self, tmp_path):
        _, eval_dir = _setup_compiled_eval(tmp_path)
        lock_path = freeze(eval_dir)
        data = load_lock(lock_path)
        assert isinstance(data, dict)
        assert "content_hash" in data

    def test_load_lock_missing_file_raises(self, tmp_path):
        with pytest.raises(SystemExit, match="not found"):
            load_lock(tmp_path / "nonexistent.lock")
