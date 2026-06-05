"""
Emit a pytest check file for each acceptance criterion.

If the LLM has enough context to write a meaningful assertion, it does.
If not, it emits a `pytest.skip(...)` with a clear TODO — never a silent pass.
"""
from __future__ import annotations

import re
from pathlib import Path


_EMIT_PROMPT = """\
Write a single pytest function for this acceptance criterion.

CRITERION
---------
ID:   {crit_id}
Text: {crit_text}

SPEC CONTEXT
------------
{spec_context}

Rules:
1. Function name must be exactly: {check_name}
2. Import only stdlib modules and pytest.  No third-party imports.
3. If you have sufficient context to write a real assertion, do so.
4. If you need the target repo's module structure or a running server,
   write:  pytest.skip("TODO: implement — needs repo integration")
   so the test is visible but does not silently pass.
5. Respond with ONLY the Python source (no prose, no fences).
"""

_HEADER = '''\
"""Acceptance check: {crit_text}"""
import pytest
'''


def emit_check(
    criterion: dict,
    harness_dir: Path,
    spec_context: str = "",
    backend=None,
) -> Path:
    """
    Generate a pytest file for criterion and write it to harness_dir.

    Returns the path of the written file.
    """
    if backend is None:
        from .backend import run_claude as backend  # type: ignore[assignment]

    crit_id: str = criterion["id"]
    crit_text: str = criterion["text"]
    check_name: str = criterion["check_name"]

    prompt = _EMIT_PROMPT.format(
        crit_id=crit_id,
        crit_text=crit_text,
        check_name=check_name,
        spec_context=spec_context.strip() or "(no additional spec context)",
    )
    raw = backend(prompt)
    body = _clean_code(raw, check_name, crit_text)

    file_name = f"test_{crit_id.lower().replace('-', '_')}.py"
    out = harness_dir / file_name
    out.write_text(_HEADER.format(crit_text=crit_text) + "\n" + body + "\n")
    return out


def _clean_code(raw: str, check_name: str, crit_text: str) -> str:
    """Strip markdown fences and ensure the expected function name is present."""
    code = re.sub(r"```(?:python)?\s*", "", raw).strip()
    code = re.sub(r"```\s*$", "", code).strip()
    if f"def {check_name}" not in code:
        # LLM ignored the name — wrap whatever it gave us
        code = (
            f"def {check_name}():\n"
            f"    # LLM output did not match expected function name; manual review needed.\n"
            f'    pytest.skip("TODO: implement — LLM output mismatch")\n'
        )
    return code
