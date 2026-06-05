"""Phase 1: integrity.compute() — stable, tamper-evident SHA-256."""
import shutil
from pathlib import Path

import pytest

from specgate.integrity import compute

FIXTURE_HARNESS = Path(__file__).parent / "fixtures" / "harness"


class TestComputeHash:
    def test_stable_across_calls(self, tmp_path):
        shutil.copytree(FIXTURE_HARNESS, tmp_path / "harness")
        h1 = compute(tmp_path / "harness")
        h2 = compute(tmp_path / "harness")
        assert h1 == h2

    def test_returns_hex_string(self, tmp_path):
        shutil.copytree(FIXTURE_HARNESS, tmp_path / "harness")
        h = compute(tmp_path / "harness")
        assert len(h) == 64
        assert all(c in "0123456789abcdef" for c in h)

    def test_changes_when_file_content_changes(self, tmp_path):
        shutil.copytree(FIXTURE_HARNESS, tmp_path / "harness")
        h_before = compute(tmp_path / "harness")
        target = list((tmp_path / "harness").iterdir())[0]
        target.write_text(target.read_text() + "\n# tampered\n")
        h_after = compute(tmp_path / "harness")
        assert h_before != h_after

    def test_changes_when_file_added(self, tmp_path):
        shutil.copytree(FIXTURE_HARNESS, tmp_path / "harness")
        h_before = compute(tmp_path / "harness")
        (tmp_path / "harness" / "new_file.py").write_text("# new\n")
        h_after = compute(tmp_path / "harness")
        assert h_before != h_after

    def test_changes_when_file_removed(self, tmp_path):
        shutil.copytree(FIXTURE_HARNESS, tmp_path / "harness")
        h_before = compute(tmp_path / "harness")
        target = list((tmp_path / "harness").iterdir())[0]
        target.unlink()
        h_after = compute(tmp_path / "harness")
        assert h_before != h_after

    def test_changes_when_file_renamed(self, tmp_path):
        shutil.copytree(FIXTURE_HARNESS, tmp_path / "harness")
        h_before = compute(tmp_path / "harness")
        old = list((tmp_path / "harness").iterdir())[0]
        old.rename(old.parent / "renamed_file.py")
        h_after = compute(tmp_path / "harness")
        assert h_before != h_after

    def test_empty_dir_is_stable(self, tmp_path):
        d = tmp_path / "empty_harness"
        d.mkdir()
        h1 = compute(d)
        h2 = compute(d)
        assert h1 == h2

    def test_different_dirs_with_same_content_match(self, tmp_path):
        shutil.copytree(FIXTURE_HARNESS, tmp_path / "a")
        shutil.copytree(FIXTURE_HARNESS, tmp_path / "b")
        assert compute(tmp_path / "a") == compute(tmp_path / "b")
