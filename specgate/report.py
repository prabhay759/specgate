"""Render a Report to JSON and human-readable text; set process exit code."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .models import Report


def write_report(report: Report, out_path: Path) -> None:
    """Write report.json."""
    out_path.write_text(json.dumps(report.to_dict(), indent=2))


def render_human(report: Report) -> str:
    """Return a human-readable summary string."""
    lines: list[str] = []
    gate = "PASS" if report.hard_gate_pass else "FAIL"
    lines.append(f"=== specgate report ===")
    lines.append(f"Hard gate: {gate}")
    lines.append(f"Eval hash: {report.eval_hash[:16]}...")
    lines.append("")

    if report.deterministic:
        lines.append("Deterministic criteria:")
        for r in report.deterministic:
            mark = "✓" if r.passed else "✗"
            lines.append(f"  {mark} {r.id}")
            if not r.passed and r.detail:
                for detail_line in r.detail.splitlines()[:8]:
                    lines.append(f"      {detail_line}")
    else:
        lines.append("Deterministic criteria: (none)")

    lines.append("")

    if report.rubric:
        lines.append("Rubric criteria:")
        for r in report.rubric:
            mark = "✓" if r.passed else "✗"
            lines.append(
                f"  {mark} {r.id}  score={r.score}/{r.threshold} "
                f"(threshold ≥{r.threshold})"
            )
            if r.detail:
                lines.append(f"      {r.detail}")
    else:
        lines.append("Rubric criteria: (none)")

    lines.append("")
    lines.append(f"Exit code will be: {'0 (pass)' if report.hard_gate_pass else '1 (fail)'}")
    return "\n".join(lines)


def print_and_exit(report: Report, json_path: Path) -> None:
    """Write report.json, print summary, exit with correct code."""
    write_report(report, json_path)
    print(render_human(report))
    sys.exit(0 if report.hard_gate_pass else 1)
