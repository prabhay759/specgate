"""Execute a frozen eval against a target repo and produce a Report."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .config import JUDGE_MODEL
from .freeze import load_lock
from .llm import call_messages
from .models import (
    Criterion,
    CriterionResult,
    EvalSpec,
    Report,
    RubricResult,
)


_JUDGE_SYSTEM = (
    "You are an acceptance-eval judge. Score implementations objectively and precisely. "
    "Your only output is a JSON object with keys 'score' (integer) and 'reasoning' (string)."
)


def run_eval(lock_path: Path, target: Path, judge_model: Optional[str] = None) -> Report:
    """Grade the target repo against a frozen eval. Returns a Report."""
    lock_path = Path(lock_path).resolve()
    target = Path(target).resolve()
    lock_data = load_lock(lock_path)

    eval_dir = lock_path.parent / lock_data["eval_dir"]
    _verify_hash(eval_dir, lock_data)

    raw = json.loads((eval_dir / "criteria.json").read_text())
    spec = EvalSpec.from_dict(raw)

    deterministic_results: list[CriterionResult] = []
    rubric_results: list[RubricResult] = []

    for c in spec.criteria:
        if c.kind == "deterministic" and c.test:
            deterministic_results.append(_run_deterministic(c, eval_dir, target))
        elif c.kind == "rubric" and c.rubric:
            rubric_results.append(
                _run_rubric(c, target, model=judge_model or JUDGE_MODEL)
            )

    hard_gate_pass = all(r.passed for r in deterministic_results)

    return Report(
        eval_hash=lock_data["content_hash"],
        hard_gate_pass=hard_gate_pass,
        deterministic=deterministic_results,
        rubric=rubric_results,
    )


def _verify_hash(eval_dir: Path, lock_data: dict) -> None:
    criteria_file = eval_dir / "criteria.json"
    if not criteria_file.exists():
        raise SystemExit(f"error: {criteria_file} not found")
    raw = json.loads(criteria_file.read_text())
    spec = EvalSpec.from_dict(raw)
    computed = spec.compute_hash()
    expected = lock_data["content_hash"]
    if computed != expected:
        raise SystemExit(
            "error: eval integrity check FAILED\n"
            f"  lock hash:     {expected}\n"
            f"  computed hash: {computed}\n"
            "The eval was modified after being frozen. Grading refused."
        )


def _run_deterministic(c: Criterion, eval_dir: Path, target: Path) -> CriterionResult:
    test_file = eval_dir / "tests" / c.test.path
    if not test_file.exists():
        return CriterionResult(
            id=c.id, passed=False, detail=f"Test file not found: {test_file}"
        )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-v", "--tb=short", "-q"],
        capture_output=True,
        text=True,
        cwd=target,
    )
    passed = result.returncode == 0
    detail = (result.stdout + result.stderr).strip()
    return CriterionResult(id=c.id, passed=passed, detail=detail)


def _run_rubric(c: Criterion, target: Path, model: str) -> RubricResult:
    content = _collect_target_content(target)
    user_msg = (
        f"{c.rubric.judge_prompt}\n\n"
        "---\n"
        "Target implementation:\n\n"
        f"<implementation>\n{content}\n</implementation>\n\n"
        f"Score from 1 to {c.rubric.scale} (integer). "
        f"Respond with ONLY valid JSON: "
        f'{{\"score\": <int>, \"reasoning\": \"<brief>\"}}'
    )
    try:
        raw = call_messages(
            [{"role": "user", "content": user_msg}],
            model=model,
            system=_JUDGE_SYSTEM,
            max_tokens=512,
        )
        data = _parse_judge_response(raw)
        score = int(data["score"])
        reasoning = str(data.get("reasoning", ""))
    except Exception as exc:
        return RubricResult(
            id=c.id,
            score=0,
            threshold=c.rubric.threshold,
            passed=False,
            detail=f"Judge call failed: {exc}",
        )
    passed = score >= c.rubric.threshold
    return RubricResult(
        id=c.id,
        score=score,
        threshold=c.rubric.threshold,
        passed=passed,
        detail=reasoning,
    )


def _parse_judge_response(text: str) -> dict:
    """Extract the JSON object from a judge response, tolerating prose around it."""
    text = re.sub(r"```(?:json)?\s*", "", text).strip()
    match = re.search(r"\{[^{}]+\}", text, re.DOTALL)
    if match:
        return json.loads(match.group())
    return json.loads(text)


def _collect_target_content(target: Path, max_chars: int = 60_000) -> str:
    """Collect text file contents from target repo for the judge."""
    _SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".tox"}
    _TEXT_EXTS = {
        ".py", ".txt", ".md", ".html", ".htm", ".jinja", ".j2",
        ".yaml", ".yml", ".json", ".toml", ".cfg", ".ini",
        ".ts", ".tsx", ".js", ".jsx", ".css", ".scss",
    }
    parts: list[str] = []
    total = 0

    for path in sorted(target.rglob("*")):
        if not path.is_file():
            continue
        if any(part in _SKIP_DIRS or part.startswith(".") for part in path.parts[len(target.parts):]):
            continue
        if path.suffix.lower() not in _TEXT_EXTS:
            continue
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        rel = str(path.relative_to(target))
        header = f"=== {rel} ===\n"
        available = max_chars - total
        if available <= len(header) + 50:
            break
        if len(text) > available - len(header):
            text = text[: available - len(header)] + "\n...[truncated]"
        entry = header + text
        parts.append(entry)
        total += len(entry)
        if total >= max_chars:
            break

    return "\n\n".join(parts) if parts else "(no readable files found in target)"
