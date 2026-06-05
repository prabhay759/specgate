"""Phase 1: manifest.py — round-trip read/write and validation."""
import json
from pathlib import Path

import pytest

from specgate.manifest import load, load_state, save, save_state


def _write_valid(path: Path) -> dict:
    data = {
        "spec_path": "issues/1.md",
        "generated_at": "2026-06-05T00:00:00Z",
        "approved": False,
        "criteria": [{"id": "AC-1", "text": "returns 200", "check": "harness/t.py::f"}],
    }
    path.write_text(json.dumps(data))
    return data


class TestLoad:
    def test_loads_valid_manifest(self, tmp_path):
        p = tmp_path / "manifest.json"
        expected = _write_valid(p)
        data = load(p)
        assert data["spec_path"] == expected["spec_path"]
        assert data["criteria"] == expected["criteria"]

    def test_raises_if_missing(self, tmp_path):
        with pytest.raises(SystemExit, match="not found"):
            load(tmp_path / "manifest.json")

    def test_raises_on_malformed_json(self, tmp_path):
        p = tmp_path / "manifest.json"
        p.write_text("{bad json}")
        with pytest.raises(SystemExit, match="malformed"):
            load(p)

    def test_raises_on_missing_required_fields(self, tmp_path):
        p = tmp_path / "manifest.json"
        p.write_text(json.dumps({"spec_path": "x"}))
        with pytest.raises(SystemExit, match="missing"):
            load(p)


class TestSave:
    def test_roundtrip(self, tmp_path):
        p = tmp_path / "manifest.json"
        original = _write_valid(p)
        saved = load(p)
        save(p, saved)
        reloaded = load(p)
        assert reloaded == saved


class TestState:
    def test_default_state_when_missing(self, tmp_path):
        state = load_state(tmp_path / "state.json")
        assert state["block_count"] == 0
        assert state["last_result"] is None

    def test_roundtrip(self, tmp_path):
        p = tmp_path / "state.json"
        original = {"block_count": 3, "last_result": "FAIL", "last_run": "2026-06-05T00:00:00Z"}
        save_state(p, original)
        assert load_state(p) == original
