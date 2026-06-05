"""specgate CLI — argparse subcommand dispatch."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


# ──────────────────────────────────────────────────────────────────────────────
# Subcommand implementations
# ──────────────────────────────────────────────────────────────────────────────

def _cmd_init(args: argparse.Namespace) -> None:
    from .config import CLAUDE_SETTINGS_REL

    target = Path(args.target_dir).resolve()
    specgate_dir = target / ".specgate"
    harness_dir = specgate_dir / "harness"
    harness_dir.mkdir(parents=True, exist_ok=True)

    # Write a placeholder state.json if not present
    state_path = specgate_dir / "state.json"
    if not state_path.exists():
        state_path.write_text(json.dumps({"block_count": 0, "last_result": None, "last_run": None}, indent=2))

    # Merge Stop hook into .claude/settings.json (never clobber existing hooks)
    settings_path = target / CLAUDE_SETTINGS_REL
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    _merge_hook(settings_path)

    print(
        f"Initialized .specgate/ in {target}\n"
        f"Stop hook added to {settings_path}\n\n"
        f"Next step:\n"
        f"  specgate generate <spec.md>"
    )


def _cmd_generate(args: argparse.Namespace) -> None:
    from .config import require_specgate_dir
    from .generation.backend import run_claude
    from .generation.extract import extract_criteria
    from .generation.emit import emit_check
    from .manifest import save

    spec_path = Path(args.spec_file)
    if not spec_path.exists():
        sys.exit(f"error: spec file not found: {spec_path}")

    spec_text = spec_path.read_text()
    specgate_dir = require_specgate_dir()
    harness_dir = specgate_dir / "harness"
    harness_dir.mkdir(exist_ok=True)

    print(f"Extracting criteria from {spec_path}…")
    criteria = extract_criteria(spec_text)
    print(f"Found {len(criteria)} criteria. Generating checks…")

    generated_criteria = []
    for c in criteria:
        check_file = emit_check(c, harness_dir, spec_context=spec_text)
        check_path = f"harness/{check_file.name}::{c['check_name']}"
        entry = {"id": c["id"], "text": c["text"], "check": check_path}
        generated_criteria.append(entry)
        print(f"  {c['id']}: {c['text']}")
        print(f"         → {check_file.relative_to(specgate_dir.parent)}")

    from datetime import datetime, timezone
    manifest = {
        "spec_path": str(spec_path),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "approved": False,
        "harness_sha256": None,
        "criteria": generated_criteria,
    }
    save(specgate_dir / "manifest.json", manifest)
    print(
        f"\nGenerated {len(criteria)} check(s) in .specgate/harness/\n"
        f"manifest.json written with approved=false\n\n"
        f"Review the criteria above and the generated checks, then run:\n"
        f"  specgate freeze"
    )


def _cmd_freeze(args: argparse.Namespace) -> None:
    from .config import require_specgate_dir
    from .integrity import compute
    from .manifest import load, save
    from datetime import datetime, timezone

    specgate_dir = require_specgate_dir()
    harness_dir = specgate_dir / "harness"

    if not harness_dir.exists() or not any(harness_dir.iterdir()):
        sys.exit("error: .specgate/harness/ is empty. Run `specgate generate` first.")

    manifest = load(specgate_dir / "manifest.json")

    harness_hash = compute(harness_dir)
    manifest["harness_sha256"] = harness_hash
    manifest["approved"] = True
    manifest["frozen_at"] = datetime.now(timezone.utc).isoformat()
    save(specgate_dir / "manifest.json", manifest)

    print(
        f"Harness frozen.\n"
        f"  SHA-256: {harness_hash[:16]}…\n"
        f"  approved: true\n\n"
        f"The Stop hook will now enforce these criteria on every agent turn-end.\n"
        f"Run `specgate check` to verify manually."
    )


def _cmd_check(args: argparse.Namespace) -> None:
    from .config import require_specgate_dir
    from .gate import run_check

    specgate_dir = require_specgate_dir()
    result = run_check(specgate_dir)

    print(f"specgate check — {specgate_dir.parent.name}/.specgate/")
    if result.statuses:
        for cs in result.statuses:
            mark = "✓" if cs.passed else "✗"
            print(f"  {mark} {cs.id}: {cs.text}")
            if not cs.passed and cs.detail:
                for line in cs.detail.splitlines()[:6]:
                    print(f"         {line}")
    else:
        print("  (no criteria run)")

    print()
    if result.all_pass:
        print("PASS — all criteria satisfied.")
        sys.exit(0)
    else:
        print(f"FAIL — {sum(1 for s in result.statuses if not s.passed)} criterion/criteria not satisfied.")
        if result.block_count:
            print(f"Block count: {result.block_count}")
        sys.exit(1)


def _cmd_status(args: argparse.Namespace) -> None:
    from .config import require_specgate_dir
    from .integrity import compute
    from .manifest import load, load_state

    specgate_dir = require_specgate_dir()
    manifest = load(specgate_dir / "manifest.json")
    state = load_state(specgate_dir / "state.json")

    harness_dir = specgate_dir / "harness"
    current_hash = compute(harness_dir) if harness_dir.exists() else "(harness missing)"
    stored_hash = manifest.get("harness_sha256") or "(not frozen)"
    hash_ok = current_hash == stored_hash

    print(f"specgate status")
    print(f"  Spec:        {manifest.get('spec_path', '?')}")
    print(f"  Generated:   {manifest.get('generated_at', '?')}")
    print(f"  Approved:    {'yes' if manifest.get('approved') else 'NO — run specgate freeze'}")
    print(f"  Hash stored: {stored_hash[:16]}…" if len(str(stored_hash)) > 16 else f"  Hash stored: {stored_hash}")
    print(f"  Hash now:    {current_hash[:16]}…" if len(str(current_hash)) > 16 else f"  Hash now:    {current_hash}")
    print(f"  Hash match:  {'YES' if hash_ok else 'NO — TAMPERED'}")
    print(f"  Block count: {state.get('block_count', 0)}")
    print(f"  Last result: {state.get('last_result', 'never run')}")
    print(f"  Last run:    {state.get('last_run', 'never')}")
    print(f"  Criteria:    {len(manifest.get('criteria', []))}")

    if not hash_ok and manifest.get("approved"):
        sys.exit(1)


def _cmd_hook(args: argparse.Namespace) -> None:
    """Entrypoint for `specgate hook` — the Claude Code Stop hook command."""
    from .hooks.harness_gate import main
    main()


# ──────────────────────────────────────────────────────────────────────────────
# Settings.json helpers
# ──────────────────────────────────────────────────────────────────────────────

_HOOK_ENTRY = {"type": "command", "command": "specgate hook"}
_HOOK_WRAPPER = {"matcher": "", "hooks": [_HOOK_ENTRY]}


def _merge_hook(settings_path: Path) -> None:
    """Add the specgate Stop hook if not already present. Never clobbers other hooks."""
    try:
        data = json.loads(settings_path.read_text()) if settings_path.exists() else {}
    except (json.JSONDecodeError, OSError):
        data = {}

    hooks = data.setdefault("hooks", {})
    stop_hooks = hooks.setdefault("Stop", [])

    # Check if already wired
    for entry in stop_hooks:
        inner = entry.get("hooks", [])
        for h in inner:
            if h.get("command") == "specgate hook":
                return  # already present

    stop_hooks.append(_HOOK_WRAPPER)
    settings_path.write_text(json.dumps(data, indent=2))


# ──────────────────────────────────────────────────────────────────────────────
# Parser
# ──────────────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="specgate",
        description=(
            "Turn a spec into a frozen acceptance harness, "
            "then enforce it as a Claude Code Stop hook."
        ),
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    sub.required = True

    # init
    p = sub.add_parser("init", help="scaffold .specgate/ and wire the Stop hook")
    p.add_argument("target_dir", nargs="?", default=".", help="repo root (default: .)")
    p.set_defaults(func=_cmd_init)

    # generate
    p = sub.add_parser("generate", help="spec.md → .specgate/harness/ + manifest.json")
    p.add_argument("spec_file", help="path to the spec / issue / PRD file")
    p.set_defaults(func=_cmd_generate)

    # freeze
    p = sub.add_parser("freeze", help="lock the harness hash and set approved=true")
    p.set_defaults(func=_cmd_freeze)

    # check
    p = sub.add_parser("check", help="run the gate locally and print pass/fail")
    p.set_defaults(func=_cmd_check)

    # status
    p = sub.add_parser("status", help="show harness state, approval, block count")
    p.set_defaults(func=_cmd_status)

    # hook (internal — invoked by Claude Code Stop hook)
    p = sub.add_parser("hook", help=argparse.SUPPRESS)
    p.set_defaults(func=_cmd_hook)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
