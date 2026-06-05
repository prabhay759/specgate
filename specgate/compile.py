"""Compile acceptance criteria into an eval/ directory ready for freeze + run."""
from __future__ import annotations

import json
from pathlib import Path

from .models import Criterion, EvalSpec


def compile_eval(spec: EvalSpec, eval_dir: Path) -> Path:
    """
    Compile criteria into eval_dir.

    Layout:
        eval_dir/
          criteria.json   — canonical criteria (source of truth for hash)
          manifest.json   — id → artifact mapping
          tests/          — one .py per deterministic criterion
          rubrics/        — one .json per rubric criterion
          UNTESTABLE.md   — author kickback report
    """
    eval_dir = Path(eval_dir)
    (eval_dir / "tests").mkdir(parents=True, exist_ok=True)
    (eval_dir / "rubrics").mkdir(parents=True, exist_ok=True)

    manifest_entries = []

    for c in spec.criteria:
        if c.kind == "deterministic":
            _write_test(c, eval_dir)
            manifest_entries.append(
                {"id": c.id, "kind": c.kind, "artifact": f"tests/{c.test.path}"}
            )
        elif c.kind == "rubric":
            _write_rubric(c, eval_dir)
            manifest_entries.append(
                {"id": c.id, "kind": c.kind, "artifact": f"rubrics/{c.id}.json"}
            )
        elif c.kind == "untestable":
            manifest_entries.append(
                {"id": c.id, "kind": c.kind, "artifact": "UNTESTABLE.md"}
            )

    _write_untestable_md(spec.criteria, eval_dir)

    manifest = {
        "ticket_ref": spec.ticket_ref,
        "model": spec.model,
        "created_at": spec.created_at,
        "criteria": manifest_entries,
    }
    (eval_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))

    # criteria.json is the canonical source for hash computation
    (eval_dir / "criteria.json").write_text(
        json.dumps(spec.to_dict(), indent=2, ensure_ascii=False)
    )

    return eval_dir


def _write_test(c: Criterion, eval_dir: Path) -> None:
    if not c.test:
        return
    test_file = eval_dir / "tests" / c.test.path
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(c.test.body)


def _write_rubric(c: Criterion, eval_dir: Path) -> None:
    if not c.rubric:
        return
    rubric_file = eval_dir / "rubrics" / f"{c.id}.json"
    rubric_file.write_text(json.dumps(c.rubric.to_dict(), indent=2))


def _write_untestable_md(criteria: list[Criterion], eval_dir: Path) -> None:
    untestable = [c for c in criteria if c.kind == "untestable"]
    lines = ["# Untestable Criteria — Author Action Required\n\n"]
    if not untestable:
        lines.append("_No untestable criteria. All clauses are covered by automated or rubric checks._\n")
    else:
        lines.append(
            "The following clauses cannot be tested because they are underspecified.\n"
            "**The ticket author must clarify these before the eval can be considered complete.**\n\n"
        )
        for c in untestable:
            lines.append(f"## {c.id}\n\n")
            lines.append(f"**Source clause:** _{c.source_clause}_\n\n")
            lines.append(f"**Statement:** {c.statement}\n\n")
            lines.append(f"**Reason untestable:** {c.reason}\n\n")
            lines.append("---\n\n")
    (eval_dir / "UNTESTABLE.md").write_text("".join(lines))
