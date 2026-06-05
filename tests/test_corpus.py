"""Tests for corpus.py — append semantics and schema stability."""
import json
from pathlib import Path

import pytest

from specgate.corpus import emit
from specgate.models import CriterionResult, Report, RubricResult


def _make_report(hard_gate_pass: bool = True) -> Report:
    return Report(
        eval_hash="sha256:abc123",
        hard_gate_pass=hard_gate_pass,
        deterministic=[CriterionResult(id="C-001", passed=True, detail="ok")],
        rubric=[RubricResult(id="C-003", score=4, threshold=3, passed=True, detail="good")],
    )


class TestEmit:
    def test_creates_file_on_first_emit(self, tmp_path):
        corpus = tmp_path / "corpus.jsonl"
        emit(_make_report(), ticket_ref="t-1", model="m-1", corpus_path=corpus)
        assert corpus.exists()

    def test_appends_not_overwrites(self, tmp_path):
        corpus = tmp_path / "corpus.jsonl"
        emit(_make_report(), ticket_ref="t-1", model="m-1", corpus_path=corpus)
        emit(_make_report(), ticket_ref="t-2", model="m-1", corpus_path=corpus)
        lines = corpus.read_text().strip().splitlines()
        assert len(lines) == 2

    def test_each_line_is_valid_json(self, tmp_path):
        corpus = tmp_path / "corpus.jsonl"
        for i in range(3):
            emit(_make_report(), ticket_ref=f"t-{i}", model="m-1", corpus_path=corpus)
        for line in corpus.read_text().strip().splitlines():
            record = json.loads(line)
            assert isinstance(record, dict)

    def test_record_schema(self, tmp_path):
        corpus = tmp_path / "corpus.jsonl"
        emit(_make_report(), ticket_ref="t-1", model="opus-4", corpus_path=corpus)
        record = json.loads(corpus.read_text().strip())
        assert record["ticket_ref"] == "t-1"
        assert record["model"] == "opus-4"
        assert record["eval_hash"] == "sha256:abc123"
        assert isinstance(record["hard_gate_pass"], bool)
        assert isinstance(record["criteria"], list)
        assert "ts" in record
        assert "skills_in_context" in record

    def test_criteria_records_have_correct_kinds(self, tmp_path):
        corpus = tmp_path / "corpus.jsonl"
        emit(_make_report(), ticket_ref="t-1", model="m", corpus_path=corpus)
        record = json.loads(corpus.read_text().strip())
        by_id = {r["id"]: r for r in record["criteria"]}
        assert by_id["C-001"]["kind"] == "deterministic"
        assert by_id["C-003"]["kind"] == "rubric"
        assert "score" in by_id["C-003"]
        assert "score" not in by_id["C-001"]

    def test_failing_report_recorded_correctly(self, tmp_path):
        corpus = tmp_path / "corpus.jsonl"
        emit(_make_report(hard_gate_pass=False), ticket_ref="t-fail", model="m", corpus_path=corpus)
        record = json.loads(corpus.read_text().strip())
        assert record["hard_gate_pass"] is False

    def test_returns_corpus_path(self, tmp_path):
        corpus = tmp_path / "corpus.jsonl"
        returned = emit(_make_report(), ticket_ref="t-1", model="m", corpus_path=corpus)
        assert returned == corpus
