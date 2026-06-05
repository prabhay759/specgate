"""Append run results to corpus.jsonl for SkillOpt ingestion."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .config import DEFAULT_CORPUS_PATH
from .models import Report


def emit(
    report: Report,
    ticket_ref: str,
    model: str,
    corpus_path: Path | None = None,
    skills_in_context: list | None = None,
) -> Path:
    """
    Append one JSONL record to corpus_path.

    Schema (stable — SkillOpt reads this):
    {
      "ticket_ref": str,
      "eval_hash": str,
      "model": str,
      "ts": ISO-8601,
      "hard_gate_pass": bool,
      "criteria": [
        {"id": str, "kind": "deterministic", "passed": bool},
        {"id": str, "kind": "rubric", "score": int, "threshold": int, "passed": bool}
      ],
      "skills_in_context": []
    }
    """
    out = Path(corpus_path or DEFAULT_CORPUS_PATH)

    criteria_records = []
    for r in report.deterministic:
        criteria_records.append({"id": r.id, "kind": "deterministic", "passed": r.passed})
    for r in report.rubric:
        criteria_records.append(
            {
                "id": r.id,
                "kind": "rubric",
                "score": r.score,
                "threshold": r.threshold,
                "passed": r.passed,
            }
        )

    record = {
        "ticket_ref": ticket_ref,
        "eval_hash": report.eval_hash,
        "model": model,
        "ts": datetime.now(timezone.utc).isoformat(),
        "hard_gate_pass": report.hard_gate_pass,
        "criteria": criteria_records,
        "skills_in_context": skills_in_context or [],
    }

    with open(out, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return out
