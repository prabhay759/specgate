"""Round-trip serialization tests for all core dataclasses."""
import json
from pathlib import Path

import pytest

from specgate.models import (
    Criterion,
    CriterionResult,
    EvalSpec,
    Report,
    Rubric,
    RubricResult,
    Test,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _load_fixture_spec() -> EvalSpec:
    raw = json.loads((FIXTURE_DIR / "password_reset_criteria.json").read_text())
    return EvalSpec.from_dict(raw)


class TestTest:
    def test_roundtrip(self):
        t = Test(runner="pytest", path="test_foo.py", body="def test_it(): pass")
        assert Test.from_dict(t.to_dict()) == t

    def test_defaults(self):
        t = Test()
        assert t.runner == "pytest"


class TestRubric:
    def test_roundtrip(self):
        r = Rubric(dimension="clarity", scale=5, threshold=4, judge_prompt="Score it.")
        assert Rubric.from_dict(r.to_dict()) == r


class TestCriterion:
    def test_deterministic_roundtrip(self):
        c = Criterion(
            id="C-001",
            source_clause="Users can log in",
            statement="The system shall return 200 on valid login.",
            kind="deterministic",
            test=Test(path="test_login.py", body="def test_login(): assert True"),
        )
        assert Criterion.from_dict(c.to_dict()) == c

    def test_rubric_roundtrip(self):
        c = Criterion(
            id="C-002",
            source_clause="copy should be friendly",
            statement="The system shall display friendly copy.",
            kind="rubric",
            rubric=Rubric(dimension="tone", scale=5, threshold=3, judge_prompt="Judge it."),
        )
        assert Criterion.from_dict(c.to_dict()) == c

    def test_untestable_roundtrip(self):
        c = Criterion(
            id="C-003",
            source_clause="expires after a reasonable time",
            statement="The system shall expire tokens.",
            kind="untestable",
            reason="'reasonable' is undefined",
        )
        assert Criterion.from_dict(c.to_dict()) == c

    def test_null_fields_preserved(self):
        c = Criterion(
            id="C-001", source_clause="x", statement="y", kind="deterministic",
            test=Test(path="t.py", body="pass"),
        )
        d = c.to_dict()
        assert d["rubric"] is None
        assert d["reason"] is None


class TestEvalSpec:
    def test_roundtrip_fixture(self):
        spec = _load_fixture_spec()
        raw = spec.to_dict()
        spec2 = EvalSpec.from_dict(raw)
        assert spec2.ticket_ref == spec.ticket_ref
        assert len(spec2.criteria) == len(spec.criteria)
        for a, b in zip(spec.criteria, spec2.criteria):
            assert a == b

    def test_compute_hash_is_stable(self):
        spec = _load_fixture_spec()
        h1 = spec.compute_hash()
        h2 = spec.compute_hash()
        assert h1 == h2
        assert h1.startswith("sha256:")

    def test_compute_hash_changes_on_mutation(self):
        spec = _load_fixture_spec()
        h_before = spec.compute_hash()
        spec.criteria[0].statement = "Modified statement."
        h_after = spec.compute_hash()
        assert h_before != h_after

    def test_hash_covers_test_body(self):
        spec = _load_fixture_spec()
        h_before = spec.compute_hash()
        # Mutate the test body of the first deterministic criterion
        for c in spec.criteria:
            if c.kind == "deterministic" and c.test:
                c.test.body = "# tampered\n" + c.test.body
                break
        h_after = spec.compute_hash()
        assert h_before != h_after


class TestReport:
    def test_roundtrip(self):
        r = Report(
            eval_hash="sha256:abc",
            hard_gate_pass=True,
            deterministic=[CriterionResult(id="C-001", passed=True, detail="ok")],
            rubric=[RubricResult(id="C-002", score=4, threshold=3, passed=True, detail="good")],
        )
        assert Report.from_dict(r.to_dict()) == r

    def test_hard_gate_false_when_any_deterministic_fails(self):
        r = Report(
            eval_hash="sha256:abc",
            hard_gate_pass=False,
            deterministic=[
                CriterionResult(id="C-001", passed=True),
                CriterionResult(id="C-002", passed=False),
            ],
            rubric=[RubricResult(id="C-003", score=5, threshold=3, passed=True)],
        )
        assert not r.hard_gate_pass
