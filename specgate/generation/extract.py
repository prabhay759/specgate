"""Extract atomic, testable acceptance criteria from a spec using the LLM backend."""
from __future__ import annotations

import json
import re
from typing import Optional


_EXTRACT_PROMPT = """\
You are a requirements analyst. Analyse the specification below and extract acceptance criteria.

Rules for each criterion:
1. Must be ATOMIC — one testable behaviour, not a bundle.
2. Must be SPECIFIC — no vague language ("should work", "is fast", "appropriate").
   If a clause cannot be made specific without author input, mark it vague.
3. Must produce a SHORT, snake_case pytest function name (check_name).

If the spec contains clauses that are too vague to turn into a concrete test,
list them explicitly and set "ok": false — do not silently invent numbers or assumptions.

Respond with ONLY valid JSON (no prose, no fences):

If the spec is testable:
{{
  "ok": true,
  "criteria": [
    {{
      "id": "AC-1",
      "text": "POST /login with invalid credentials returns HTTP 401",
      "check_name": "test_login_bad_creds_returns_401"
    }}
  ]
}}

If any clause is too vague to test:
{{
  "ok": false,
  "vague_clauses": ["<verbatim vague clause>"],
  "message": "Cannot extract testable criteria until the following are clarified: ..."
}}

SPECIFICATION
=============
{spec}
=============
"""


def extract_criteria(spec_text: str, backend=None) -> list[dict]:
    """
    Run the LLM backend to extract criteria from spec_text.

    Returns a list of {"id", "text", "check_name"} dicts.
    Raises SystemExit if the spec is too vague to extract criteria from.
    """
    if backend is None:
        from .backend import run_claude as backend  # type: ignore[assignment]

    prompt = _EXTRACT_PROMPT.format(spec=spec_text.strip())
    raw = backend(prompt)
    data = _parse_json_response(raw)

    if not data.get("ok"):
        vague = "\n".join(f"  • {v}" for v in data.get("vague_clauses", []))
        msg = data.get("message", "Spec is too vague to extract testable criteria.")
        raise SystemExit(
            f"error: specgate generate refused — spec contains untestable clauses:\n"
            f"{vague}\n\n{msg}\n\n"
            "Clarify the spec before running `specgate generate`."
        )

    criteria = data.get("criteria", [])
    if not criteria:
        raise SystemExit(
            "error: LLM returned zero criteria. "
            "Check that the spec file has measurable requirements."
        )
    return criteria


def _parse_json_response(text: str) -> dict:
    """Extract the outermost JSON object from an LLM response."""
    text = re.sub(r"```(?:json)?\s*", "", text).strip()
    start = text.find("{")
    if start == -1:
        raise SystemExit(f"error: LLM did not return a JSON object:\n{text[:500]}")
    depth = 0
    in_str = False
    esc = False
    for i, ch in enumerate(text[start:], start=start):
        if esc:
            esc = False
            continue
        if ch == "\\" and in_str:
            esc = True
            continue
        if ch == '"' and not esc:
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start : i + 1])
                except json.JSONDecodeError as exc:
                    raise SystemExit(f"error: malformed JSON from LLM: {exc}")
    raise SystemExit(f"error: unterminated JSON object from LLM:\n{text[:500]}")
