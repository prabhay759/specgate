"""Tests for compile.py — check eval/ directory structure."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from specgate.compile import compile_eval
from specgate.models import EvalSpec

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _load_spec() -> EvalSpec:
    raw = json.loads((FIXTURE_DIR / "password_reset_criteria.json").read_text())
    return EvalSpec.from_dict(raw)


class TestCompileEval:
    def test_creates_eval_dir(self, tmp_path):
        spec = _load_spec()
        eval_dir = tmp_path / "eval"
        compile_eval(spec, eval_dir)
        assert eval_dir.is_dir()
        assert (eval_dir / "tests").is_dir()
        assert (eval_dir / "rubrics").is_dir()

    def test_criteria_json_written(self, tmp_path):
        spec = _load_spec()
        eval_dir = tmp_path / "eval"
        compile_eval(spec, eval_dir)
        criteria_file = eval_dir / "criteria.json"
        assert criteria_file.exists()
        reloaded = EvalSpec.from_dict(json.loads(criteria_file.read_text()))
        assert len(reloaded.criteria) == len(spec.criteria)

    def test_manifest_covers_all_criteria(self, tmp_path):
        spec = _load_spec()
        eval_dir = tmp_path / "eval"
        compile_eval(spec, eval_dir)
        manifest = json.loads((eval_dir / "manifest.json").read_text())
        ids_in_manifest = {e["id"] for e in manifest["criteria"]}
        ids_in_spec = {c.id for c in spec.criteria}
        assert ids_in_manifest == ids_in_spec

    def test_deterministic_tests_written(self, tmp_path):
        spec = _load_spec()
        eval_dir = tmp_path / "eval"
        compile_eval(spec, eval_dir)
        det_criteria = [c for c in spec.criteria if c.kind == "deterministic"]
        for c in det_criteria:
            test_file = eval_dir / "tests" / c.test.path
            assert test_file.exists(), f"Missing test file for {c.id}: {c.test.path}"

    def test_rubric_jsons_written(self, tmp_path):
        spec = _load_spec()
        eval_dir = tmp_path / "eval"
        compile_eval(spec, eval_dir)
        rub_criteria = [c for c in spec.criteria if c.kind == "rubric"]
        for c in rub_criteria:
            rubric_file = eval_dir / "rubrics" / f"{c.id}.json"
            assert rubric_file.exists()
            data = json.loads(rubric_file.read_text())
            assert "dimension" in data
            assert "threshold" in data

    def test_untestable_md_written(self, tmp_path):
        spec = _load_spec()
        eval_dir = tmp_path / "eval"
        compile_eval(spec, eval_dir)
        md = eval_dir / "UNTESTABLE.md"
        assert md.exists()
        content = md.read_text()
        unt = [c for c in spec.criteria if c.kind == "untestable"]
        for c in unt:
            assert c.id in content
            assert c.reason in content

    def test_generated_tests_are_syntactically_valid(self, tmp_path):
        """pytest --collect-only should not fail with syntax errors."""
        spec = _load_spec()
        eval_dir = tmp_path / "eval"
        compile_eval(spec, eval_dir)
        tests_dir = eval_dir / "tests"
        result = subprocess.run(
            [sys.executable, "-m", "pytest", str(tests_dir), "--collect-only", "-q"],
            capture_output=True,
            text=True,
            cwd=tmp_path,
        )
        # Collection may find 0 tests (if tests import missing modules) but must
        # not produce SyntaxError. Exit code 5 = no tests collected, which is fine.
        assert result.returncode != 3, f"pytest internal error:\n{result.stderr}"
        assert "SyntaxError" not in result.stdout + result.stderr
