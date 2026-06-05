"""Derive acceptance criteria from ticket text using an LLM."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .config import DERIVE_MODEL
from .llm import call_messages
from .models import Criterion, EvalSpec


_SYSTEM = """\
You are a requirements engineer specialising in acceptance-criteria derivation.

Your task: analyse a software ticket and produce a complete set of acceptance criteria
that can be used to test an implementation.

For EVERY atomic requirement in the ticket — including implied ones such as error cases,
single-use constraints, and idempotency — you must produce exactly one Criterion.

Classification rules
--------------------
• "deterministic" — objectively verifiable by an automated pytest test.
  Generate a complete, runnable pytest function body (with imports).
• "rubric" — quality/subjective judgment (copy clarity, UX, style).
  Define a 1-5 scoring dimension, minimum-pass threshold, and judge instructions.
• "untestable" — underspecified; needs author clarification before testing is possible.
  Give a concrete reason: what word or phrase is ambiguous, and what information is missing.

CRITICAL:
• Cover EVERY clause. Silent omissions violate spec coverage.
• Vague terms without explicit definitions → untestable.
  Examples: "reasonable", "appropriate", "as needed", performance goals without numbers.
• "untestable" is valuable output, not a failure — it IS the spec-quality gate.
• Two-stream invariant: deterministic and rubric are separate; never blend them.
"""

_USER_TMPL = """\
Analyse this ticket and derive acceptance criteria.

<ticket>
{ticket_text}
</ticket>

Respond with ONLY a JSON array (no markdown fences, no prose). Each element:
{{
  "id": "C-001",
  "source_clause": "<verbatim span from the ticket>",
  "statement": "The system shall ...",
  "kind": "deterministic" | "rubric" | "untestable",
  "test": {{
    "runner": "pytest",
    "path": "test_<feature>.py",
    "body": "<complete Python source including imports and def test_...():>"
  }},
  "rubric": {{
    "dimension": "<quality dimension being scored>",
    "scale": 5,
    "threshold": <minimum integer score to pass>,
    "judge_prompt": "<full instructions for the judge LLM, self-contained>"
  }},
  "reason": "<why this cannot be tested — what is missing or ambiguous>"
}}

Field presence rules:
• "test"   is non-null ONLY when kind = "deterministic"
• "rubric" is non-null ONLY when kind = "rubric"
• "reason" is non-null ONLY when kind = "untestable"
• All other fields are always present.

Start IDs at C-001 and increment sequentially.
"""


def _extract_json(text: str) -> str:
    """Pull the first JSON array out of an LLM response."""
    # Strip markdown fences if present
    text = re.sub(r"```(?:json)?\s*", "", text)
    text = text.strip()
    # Find the outermost array
    start = text.find("[")
    if start == -1:
        raise ValueError("No JSON array found in LLM response")
    depth = 0
    in_string = False
    escape_next = False
    for i, ch in enumerate(text[start:], start=start):
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"' and not escape_next:
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    raise ValueError("Unterminated JSON array in LLM response")


def _parse_criteria(raw: str) -> list[Criterion]:
    json_str = _extract_json(raw)
    items = json.loads(json_str)
    criteria = []
    for item in items:
        criteria.append(Criterion.from_dict(item))
    return criteria


def derive(
    ticket_text: str,
    ticket_ref: str = "unnamed",
    model: Optional[str] = None,
) -> EvalSpec:
    """Run ticket_text through the LLM and return an EvalSpec."""
    effective_model = model or DERIVE_MODEL
    prompt = _USER_TMPL.format(ticket_text=ticket_text.strip())
    raw = call_messages(
        [{"role": "user", "content": prompt}],
        model=effective_model,
        system=_SYSTEM,
        max_tokens=8192,
    )
    criteria = _parse_criteria(raw)
    return EvalSpec(
        ticket_ref=ticket_ref,
        criteria=criteria,
        model=effective_model,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def write_outputs(spec: EvalSpec, out_dir: Path = Path(".")) -> tuple[Path, Path]:
    """Write criteria.json and criteria.md next to each other. Returns (json_path, md_path)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "criteria.json"
    md_path = out_dir / "criteria.md"

    json_path.write_text(json.dumps(spec.to_dict(), indent=2, ensure_ascii=False))

    lines = [f"# Acceptance Criteria — {spec.ticket_ref}\n\n"]
    lines.append(f"Derived by model `{spec.model}` at {spec.created_at}.\n\n")
    lines.append("---\n\n")
    for c in spec.criteria:
        badge = {"deterministic": "✓ deterministic", "rubric": "◎ rubric", "untestable": "⚠ untestable"}[c.kind]
        lines.append(f"## {c.id} — {badge}\n\n")
        lines.append(f"**Source clause:** _{c.source_clause}_\n\n")
        lines.append(f"**Statement:** {c.statement}\n\n")
        if c.kind == "deterministic" and c.test:
            lines.append(f"**Test file:** `{c.test.path}`\n\n")
            lines.append("```python\n" + c.test.body + "\n```\n\n")
        elif c.kind == "rubric" and c.rubric:
            lines.append(
                f"**Dimension:** {c.rubric.dimension} | "
                f"**Scale:** 1–{c.rubric.scale} | "
                f"**Pass threshold:** ≥{c.rubric.threshold}\n\n"
            )
            lines.append(f"**Judge prompt:** {c.rubric.judge_prompt}\n\n")
        elif c.kind == "untestable":
            lines.append(f"**Reason untestable:** {c.reason}\n\n")
        lines.append("---\n\n")

    md_path.write_text("".join(lines))
    return json_path, md_path
