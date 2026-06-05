"""Core data contract: Criterion, EvalSpec, Report and helpers."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import List, Literal, Optional


@dataclass
class Test:
    runner: str = "pytest"
    path: str = ""
    body: str = ""

    def to_dict(self) -> dict:
        return {"runner": self.runner, "path": self.path, "body": self.body}

    @classmethod
    def from_dict(cls, d: dict) -> "Test":
        return cls(runner=d.get("runner", "pytest"), path=d.get("path", ""), body=d.get("body", ""))


@dataclass
class Rubric:
    dimension: str = ""
    scale: int = 5
    threshold: int = 4
    judge_prompt: str = ""

    def to_dict(self) -> dict:
        return {
            "dimension": self.dimension,
            "scale": self.scale,
            "threshold": self.threshold,
            "judge_prompt": self.judge_prompt,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Rubric":
        return cls(
            dimension=d.get("dimension", ""),
            scale=d.get("scale", 5),
            threshold=d.get("threshold", 4),
            judge_prompt=d.get("judge_prompt", ""),
        )


@dataclass
class Criterion:
    id: str
    source_clause: str
    statement: str
    kind: Literal["deterministic", "rubric", "untestable"]
    test: Optional[Test] = None
    rubric: Optional[Rubric] = None
    reason: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source_clause": self.source_clause,
            "statement": self.statement,
            "kind": self.kind,
            "test": self.test.to_dict() if self.test is not None else None,
            "rubric": self.rubric.to_dict() if self.rubric is not None else None,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Criterion":
        return cls(
            id=d["id"],
            source_clause=d["source_clause"],
            statement=d["statement"],
            kind=d["kind"],
            test=Test.from_dict(d["test"]) if d.get("test") else None,
            rubric=Rubric.from_dict(d["rubric"]) if d.get("rubric") else None,
            reason=d.get("reason"),
        )


@dataclass
class EvalSpec:
    ticket_ref: str
    criteria: List[Criterion]
    model: str
    created_at: str
    content_hash: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "ticket_ref": self.ticket_ref,
            "criteria": [c.to_dict() for c in self.criteria],
            "model": self.model,
            "created_at": self.created_at,
            "content_hash": self.content_hash,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "EvalSpec":
        return cls(
            ticket_ref=d["ticket_ref"],
            criteria=[Criterion.from_dict(c) for c in d.get("criteria", [])],
            model=d.get("model", ""),
            created_at=d.get("created_at", ""),
            content_hash=d.get("content_hash"),
        )

    def compute_hash(self) -> str:
        normalized = json.dumps(
            [c.to_dict() for c in self.criteria], sort_keys=True, ensure_ascii=False
        )
        return "sha256:" + hashlib.sha256(normalized.encode()).hexdigest()


@dataclass
class CriterionResult:
    id: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "passed": self.passed, "detail": self.detail}

    @classmethod
    def from_dict(cls, d: dict) -> "CriterionResult":
        return cls(id=d["id"], passed=d["passed"], detail=d.get("detail", ""))


@dataclass
class RubricResult:
    id: str
    score: int
    threshold: int
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "score": self.score,
            "threshold": self.threshold,
            "passed": self.passed,
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "RubricResult":
        return cls(
            id=d["id"],
            score=d["score"],
            threshold=d["threshold"],
            passed=d["passed"],
            detail=d.get("detail", ""),
        )


@dataclass
class Report:
    eval_hash: str
    hard_gate_pass: bool
    deterministic: List[CriterionResult]
    rubric: List[RubricResult]

    def to_dict(self) -> dict:
        return {
            "eval_hash": self.eval_hash,
            "hard_gate_pass": self.hard_gate_pass,
            "deterministic": [r.to_dict() for r in self.deterministic],
            "rubric": [r.to_dict() for r in self.rubric],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Report":
        return cls(
            eval_hash=d["eval_hash"],
            hard_gate_pass=d["hard_gate_pass"],
            deterministic=[CriterionResult.from_dict(r) for r in d.get("deterministic", [])],
            rubric=[RubricResult.from_dict(r) for r in d.get("rubric", [])],
        )
