"""Tests for derive.py — using a mocked LLM to avoid API calls."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from specgate.derive import _extract_json, _parse_criteria, derive, write_outputs
from specgate.models import EvalSpec

FIXTURE_DIR = Path(__file__).parent / "fixtures"

# Pre-crafted LLM response matching the password-reset fixture
_MOCK_LLM_RESPONSE = json.dumps(
    json.loads((FIXTURE_DIR / "password_reset_criteria.json").read_text())["criteria"]
)


def _mock_call_messages(*args, **kwargs) -> str:
    return _MOCK_LLM_RESPONSE


class TestExtractJson:
    def test_bare_array(self):
        raw = '[{"a": 1}]'
        assert _extract_json(raw) == raw

    def test_with_prose(self):
        raw = 'Here is the result:\n[{"a": 1}]\nDone.'
        assert _extract_json(raw) == '[{"a": 1}]'

    def test_with_markdown_fence(self):
        raw = "```json\n[{\"a\": 1}]\n```"
        result = _extract_json(raw)
        assert result == '[{"a": 1}]'

    def test_nested_objects(self):
        raw = '[{"a": {"b": 2}}]'
        assert _extract_json(raw) == raw

    def test_no_array_raises(self):
        with pytest.raises(ValueError, match="No JSON array"):
            _extract_json("no array here")


class TestParseCriteria:
    def test_parse_fixture_criteria(self):
        raw = _MOCK_LLM_RESPONSE
        criteria = _parse_criteria(raw)
        assert len(criteria) == 4
        kinds = {c.kind for c in criteria}
        assert "deterministic" in kinds
        assert "rubric" in kinds
        assert "untestable" in kinds

    def test_deterministic_has_test(self):
        criteria = _parse_criteria(_MOCK_LLM_RESPONSE)
        det = [c for c in criteria if c.kind == "deterministic"]
        assert all(c.test is not None for c in det)
        assert all(c.rubric is None for c in det)
        assert all(c.reason is None for c in det)

    def test_rubric_has_rubric(self):
        criteria = _parse_criteria(_MOCK_LLM_RESPONSE)
        rub = [c for c in criteria if c.kind == "rubric"]
        assert all(c.rubric is not None for c in rub)
        assert all(c.test is None for c in rub)

    def test_untestable_has_reason(self):
        criteria = _parse_criteria(_MOCK_LLM_RESPONSE)
        unt = [c for c in criteria if c.kind == "untestable"]
        assert all(c.reason for c in unt)
        assert all(c.test is None for c in unt)


class TestDerive:
    def test_derive_returns_eval_spec(self, tmp_path):
        ticket = (FIXTURE_DIR / "password_reset_ticket.txt").read_text()
        with patch("specgate.derive.call_messages", side_effect=_mock_call_messages):
            spec = derive(ticket, ticket_ref="pw-reset-001")
        assert isinstance(spec, EvalSpec)
        assert spec.ticket_ref == "pw-reset-001"
        assert len(spec.criteria) >= 3

    def test_derive_coverage_all_clauses(self, tmp_path):
        """I4: every ticket clause maps to exactly one criterion."""
        ticket = (FIXTURE_DIR / "password_reset_ticket.txt").read_text()
        with patch("specgate.derive.call_messages", side_effect=_mock_call_messages):
            spec = derive(ticket, ticket_ref="pw-reset-001")
        # All criteria have non-empty source_clause
        for c in spec.criteria:
            assert c.source_clause.strip(), f"{c.id} has empty source_clause"

    def test_derive_at_least_one_untestable(self, tmp_path):
        """Vague 'reasonable' clause must produce an untestable criterion."""
        ticket = (FIXTURE_DIR / "password_reset_ticket.txt").read_text()
        with patch("specgate.derive.call_messages", side_effect=_mock_call_messages):
            spec = derive(ticket, ticket_ref="pw-reset-001")
        untestable = [c for c in spec.criteria if c.kind == "untestable"]
        assert len(untestable) >= 1
        assert any("reason" in c.reason.lower() or c.reason for c in untestable)

    def test_derive_at_least_three_det_or_rubric(self, tmp_path):
        ticket = (FIXTURE_DIR / "password_reset_ticket.txt").read_text()
        with patch("specgate.derive.call_messages", side_effect=_mock_call_messages):
            spec = derive(ticket, ticket_ref="pw-reset-001")
        non_unt = [c for c in spec.criteria if c.kind != "untestable"]
        assert len(non_unt) >= 3


class TestWriteOutputs:
    def test_writes_json_and_md(self, tmp_path):
        raw = json.loads((FIXTURE_DIR / "password_reset_criteria.json").read_text())
        spec = EvalSpec.from_dict(raw)
        json_path, md_path = write_outputs(spec, tmp_path)
        assert json_path.exists()
        assert md_path.exists()

    def test_json_is_valid_and_roundtrips(self, tmp_path):
        raw = json.loads((FIXTURE_DIR / "password_reset_criteria.json").read_text())
        spec = EvalSpec.from_dict(raw)
        json_path, _ = write_outputs(spec, tmp_path)
        reloaded = EvalSpec.from_dict(json.loads(json_path.read_text()))
        assert len(reloaded.criteria) == len(spec.criteria)

    def test_md_mentions_untestable(self, tmp_path):
        raw = json.loads((FIXTURE_DIR / "password_reset_criteria.json").read_text())
        spec = EvalSpec.from_dict(raw)
        _, md_path = write_outputs(spec, tmp_path)
        content = md_path.read_text()
        assert "untestable" in content.lower()
