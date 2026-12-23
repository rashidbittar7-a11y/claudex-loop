#!/usr/bin/env python3
"""Decision logic for the Claudex GitHub Actions loop. Standard library only.

Makes no model calls and holds no credentials. Always run from the commit that
triggered the workflow, never from a commit an agent produced.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parents[1] / "skills/claudex-loop/scripts/runner.py"
SPEC = importlib.util.spec_from_file_location("claudex_runner", RUNNER)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)

PLATFORMS = ("ubuntu-latest", "windows-latest", "macos-latest")
MAX_FIXES_PER_PR = 6  # across all runs; each run is separately capped at two
LOG_CHARS = 12000


def load_review(path: Path) -> tuple[dict | None, str]:
    """Return a validated review, or None and the reason. Never guesses approval."""
    try:
        return runner.validate_review(json.loads(path.read_text(encoding="utf-8"))), ""
    except (OSError, ValueError, runner.RunError) as exc:
        return None, str(exc) or type(exc).__name__


def load_tests(root: Path) -> dict[str, tuple[bool, str]]:
    """A platform without a recorded exit code of 0 counts as failed."""
    results = {}
    for name in PLATFORMS:
        try:
            code = (root / name / "exit-code").read_text(encoding="utf-8").strip()
        except OSError:
            code = "missing"
        try:
            log = (root / name / "test.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            log = "No test log was produced."
        results[name] = (code == "0", log)
    return results


def decide(reviews: dict, tests: dict, fixer: str, previous_fixes: int) -> tuple[str, str]:
    """Return (verdict, fixer to run or ''). Only a complete green round is APPROVED."""
    if any(review is None for review in reviews.values()):
        return "ERROR", ""
    verdicts = {review["verdict"] for review in reviews.values()}
    if "BLOCKED" in verdicts:
        return "BLOCKED", ""
    if verdicts == {"APPROVED"} and all(ok for ok, _ in tests.values()):
        return "APPROVED", ""
    if fixer == "none" or previous_fixes >= MAX_FIXES_PER_PR:
        return "REVISE", ""
    return "REVISE", fixer


def one_line(text: str) -> str:
    # A zero-width space keeps model text from notifying people.
    return " ".join(text.split()).replace("@", "@\u200b")


def summary(number: str, reviews: dict, errors: dict, tests: dict, verdict: str, fix: str) -> str:
    lines = [f"### Round {number}: {verdict}", ""]
    lines.append("Tests: " + ", ".join(f"{name} {'passed' if ok else 'FAILED'}" for name, (ok, _) in tests.items()))
    for name, review in reviews.items():
        lines.append("")
        if review is None:
            lines.append(f"**{name}**: no valid review ({one_line(errors[name])[:300]})")
            continue
        lines.append(f"**{name}**: {review['verdict']}. {one_line(review['summary'])}")
        for item in review["findings"]:
            lines.append(f"- **{item['severity']}** {one_line(item['path'])}: {one_line(item['evidence'])} "
                         f"Fix: {one_line(item['fix'])}")
        for item in review["limitations"]:
            lines.append(f"- Limitation: {one_line(item)}")
    if fix:
        lines += ["", f"{fix} was asked to fix this."]
    return "\n".join(lines) + "\n"


def fix_prompt(reviews: dict, tests: dict) -> str:
    parts = [(HERE / "fix.md").read_text(encoding="utf-8"), "\n## Review findings (JSON)\n"]
    parts.append(json.dumps({name: review["findings"] for name, review in reviews.items()},
                            indent=2, ensure_ascii=False))
    for name, (ok, log) in tests.items():
        if not ok:
            parts.append(f"\n## Failing tests on {name} (end of log)\n\n{log[-LOG_CHARS:]}")
    return "\n".join(parts) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("schema")
    round_ = sub.add_parser("decide")
    round_.add_argument("--input", type=Path, required=True)
    round_.add_argument("--output", type=Path, required=True)
    round_.add_argument("--round", required=True)
    round_.add_argument("--fixer", choices=("claude", "codex", "none"), required=True)
    round_.add_argument("--previous-fixes", type=int, required=True)
    args = parser.parse_args(argv)
    if args.mode == "schema":
        print(json.dumps(runner.REVIEW_SCHEMA, separators=(",", ":")))
        return 0
    loaded = {name: load_review(args.input / name / "review.json") for name in runner.PROVIDERS}
    reviews = {name: review for name, (review, _) in loaded.items()}
    errors = {name: error for name, (_, error) in loaded.items()}
    tests = load_tests(args.input)
    verdict, fix = decide(reviews, tests, args.fixer, args.previous_fixes)
    args.output.mkdir(parents=True, exist_ok=True)
    text = summary(args.round, reviews, errors, tests, verdict, fix)
    (args.output / f"summary-{args.round}.md").write_text(text, encoding="utf-8")
    if fix:
        (args.output / "fix.md").write_text(fix_prompt(reviews, tests), encoding="utf-8")
    print(f"verdict={verdict}\nfix={fix}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
