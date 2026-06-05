"""specgate CLI — argparse subcommands, each delegating to a module."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _cmd_derive(args: argparse.Namespace) -> None:
    from . import derive as derive_mod

    if args.file:
        ticket_text = Path(args.file).read_text()
    elif args.text:
        ticket_text = args.text
    elif args.ticket and args.ticket != "-":
        p = Path(args.ticket)
        if p.exists():
            ticket_text = p.read_text()
        else:
            ticket_text = args.ticket
    else:
        print("Reading ticket from stdin… (Ctrl-D to finish)", file=sys.stderr)
        ticket_text = sys.stdin.read()

    if not ticket_text.strip():
        sys.exit("error: ticket text is empty")

    ticket_ref = args.ref or "unnamed"
    out_dir = Path(args.out_dir)

    print(f"Deriving criteria for '{ticket_ref}'…", file=sys.stderr)
    spec = derive_mod.derive(ticket_text, ticket_ref=ticket_ref, model=args.model)
    json_path, md_path = derive_mod.write_outputs(spec, out_dir)

    n = len(spec.criteria)
    kinds = {c.kind for c in spec.criteria}
    print(
        f"Derived {n} criteria ({', '.join(sorted(kinds))}).\n"
        f"  JSON: {json_path}\n"
        f"  Markdown: {md_path}\n\n"
        f"Review criteria.md, then run:\n"
        f"  specgate compile {json_path}"
    )


def _cmd_compile(args: argparse.Namespace) -> None:
    from . import compile as compile_mod
    from .models import EvalSpec

    criteria_file = Path(args.criteria_json)
    if not criteria_file.exists():
        sys.exit(f"error: {criteria_file} not found")

    raw = json.loads(criteria_file.read_text())
    spec = EvalSpec.from_dict(raw)
    eval_dir = Path(args.eval_dir)

    print(f"Compiling {len(spec.criteria)} criteria → {eval_dir}/", file=sys.stderr)
    compile_mod.compile_eval(spec, eval_dir)

    det = sum(1 for c in spec.criteria if c.kind == "deterministic")
    rub = sum(1 for c in spec.criteria if c.kind == "rubric")
    unt = sum(1 for c in spec.criteria if c.kind == "untestable")
    print(
        f"Compiled: {det} deterministic, {rub} rubric, {unt} untestable.\n"
        f"Review eval/ (especially tests/), then run:\n"
        f"  specgate freeze {eval_dir}"
    )


def _cmd_freeze(args: argparse.Namespace) -> None:
    from . import freeze as freeze_mod

    eval_dir = Path(args.eval_dir)
    print(f"Freezing {eval_dir}/…", file=sys.stderr)
    lock_path = freeze_mod.freeze(eval_dir)
    print(
        f"Frozen. eval.lock written to {lock_path}\n"
        f"eval/ is now read-only.\n\n"
        f"Run the eval with:\n"
        f"  specgate run {lock_path} --target <repo-path>"
    )


def _cmd_run(args: argparse.Namespace) -> None:
    from . import run as run_mod
    from . import report as report_mod
    from .freeze import load_lock

    lock_path = Path(args.lock)
    target = Path(args.target)
    if not target.exists():
        sys.exit(f"error: target directory '{target}' not found")

    out_path = Path(args.output)
    print(f"Running eval against {target}…", file=sys.stderr)
    report = run_mod.run_eval(lock_path, target, judge_model=args.judge_model)
    report_mod.print_and_exit(report, out_path)
    # print_and_exit calls sys.exit — unreachable


def _cmd_emit(args: argparse.Namespace) -> None:
    from . import corpus as corpus_mod
    from .models import Report
    from .freeze import load_lock

    report_file = Path(args.report_json)
    if not report_file.exists():
        sys.exit(f"error: {report_file} not found")
    report = Report.from_dict(json.loads(report_file.read_text()))

    lock_path = Path(args.lock) if args.lock else None
    ticket_ref = args.ref or "unnamed"
    model = args.model or "unknown"

    if lock_path:
        lock_data = load_lock(lock_path)
        ticket_ref = lock_data.get("ticket_ref", ticket_ref)

    out = corpus_mod.emit(
        report,
        ticket_ref=ticket_ref,
        model=model,
        corpus_path=Path(args.corpus) if args.corpus else None,
    )
    print(f"Appended record to {out}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="specgate",
        description="Spec→Eval harness: derive, compile, freeze, run, emit.",
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    sub.required = True

    # ── derive ──────────────────────────────────────────────────────────────
    p_derive = sub.add_parser("derive", help="ticket text → criteria.json + criteria.md")
    p_derive.add_argument("ticket", nargs="?", default="-",
                          help="ticket file path, inline text, or '-' for stdin (default)")
    p_derive.add_argument("--file", metavar="PATH", help="read ticket from file")
    p_derive.add_argument("--text", metavar="TEXT", help="inline ticket text")
    p_derive.add_argument("--ref", metavar="REF", default="unnamed",
                          help="ticket reference/ID (default: unnamed)")
    p_derive.add_argument("--model", metavar="MODEL",
                          help="override derive model (default: config.DERIVE_MODEL)")
    p_derive.add_argument("--out-dir", metavar="DIR", default=".",
                          help="output directory for criteria files (default: .)")
    p_derive.set_defaults(func=_cmd_derive)

    # ── compile ─────────────────────────────────────────────────────────────
    p_compile = sub.add_parser("compile", help="criteria.json → eval/ directory")
    p_compile.add_argument("criteria_json", help="path to criteria.json")
    p_compile.add_argument("--eval-dir", metavar="DIR", default="eval",
                           help="output eval directory (default: eval)")
    p_compile.set_defaults(func=_cmd_compile)

    # ── freeze ──────────────────────────────────────────────────────────────
    p_freeze = sub.add_parser("freeze", help="eval/ → eval.lock (makes eval read-only)")
    p_freeze.add_argument("eval_dir", help="path to compiled eval directory")
    p_freeze.set_defaults(func=_cmd_freeze)

    # ── run ─────────────────────────────────────────────────────────────────
    p_run = sub.add_parser("run", help="eval.lock --target <repo> → report.json")
    p_run.add_argument("lock", help="path to eval.lock")
    p_run.add_argument("--target", metavar="REPO", required=True,
                       help="path to the implementation repo to grade")
    p_run.add_argument("--output", metavar="FILE", default="report.json",
                       help="output report file (default: report.json)")
    p_run.add_argument("--judge-model", metavar="MODEL",
                       help="override rubric judge model (default: config.JUDGE_MODEL)")
    p_run.set_defaults(func=_cmd_run)

    # ── emit ─────────────────────────────────────────────────────────────────
    p_emit = sub.add_parser("emit", help="report.json → corpus.jsonl (SkillOpt flywheel)")
    p_emit.add_argument("report_json", help="path to report.json")
    p_emit.add_argument("--lock", metavar="FILE",
                        help="path to eval.lock (for ticket_ref)")
    p_emit.add_argument("--ref", metavar="REF", default="unnamed",
                        help="ticket reference (used if --lock not provided)")
    p_emit.add_argument("--model", metavar="MODEL", default="unknown",
                        help="model name to record in corpus")
    p_emit.add_argument("--corpus", metavar="FILE",
                        help="corpus file path (default: corpus.jsonl)")
    p_emit.set_defaults(func=_cmd_emit)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
