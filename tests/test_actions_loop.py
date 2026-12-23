"""The GitHub Actions loop must stop, and must never turn a failure into an approval."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("actions_loop", ROOT / ".github/claudex/loop.py")
loop = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(loop)

GOOD = {"verdict": "APPROVED", "summary": "Fine.", "findings": [], "coverage": ["a.py"], "limitations": []}
BAD = {"verdict": "REVISE", "summary": "Broken, ask @someone.", "coverage": ["a.py"], "limitations": [],
       "findings": [{"id": "1", "severity": "high", "path": "a.py:1", "evidence": "Crashes.", "fix": "Guard it."}]}
BLOCKED = {"verdict": "BLOCKED", "summary": "No diff.", "findings": [], "coverage": [], "limitations": ["No diff"]}


class LoopTests(unittest.TestCase):
    def round(self, claude=GOOD, codex=GOOD, failing=(), missing=(), fixer="claude", previous=0):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "in", Path(tmp) / "out"
            for name, review in (("claude", claude), ("codex", codex)):
                (root / name).mkdir(parents=True)
                (root / name / "review.json").write_text(
                    review if isinstance(review, str) else json.dumps(review), encoding="utf-8")
            for name in loop.PLATFORMS:
                if name not in missing:
                    (root / name).mkdir()
                    (root / name / "exit-code").write_text("1\n" if name in failing else "0\n", encoding="utf-8")
                    (root / name / "test.log").write_text(f"log of {name}", encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                loop.main(["decide", "--input", str(root), "--output", str(out), "--round", "1",
                           "--fixer", fixer, "--previous-fixes", str(previous)])
            result = dict(line.split("=", 1) for line in stdout.getvalue().splitlines())
            prompt = out / "fix.md"
            return (result["verdict"], result["fix"], (out / "summary-1.md").read_text(encoding="utf-8"),
                    prompt.read_text(encoding="utf-8") if prompt.exists() else "")

    def test_only_a_complete_green_round_is_approved(self):
        self.assertEqual(self.round()[:2], ("APPROVED", ""))
        self.assertEqual(self.round(codex=BAD)[:2], ("REVISE", "claude"))
        self.assertEqual(self.round(claude=BAD, fixer="codex")[:2], ("REVISE", "codex"))

    def test_failed_or_missing_tests_block_approval_and_reach_the_fixer(self):
        verdict, fix, _, prompt = self.round(failing=["windows-latest"])
        self.assertEqual((verdict, fix), ("REVISE", "claude"))
        self.assertIn("log of windows-latest", prompt)
        self.assertNotIn("log of ubuntu-latest", prompt)
        self.assertEqual(self.round(missing=["macos-latest"])[0], "REVISE")

    def test_unusable_reviews_stop_without_approval_or_fix(self):
        contradictory = dict(BAD, verdict="APPROVED")
        for broken in ("", "not json", "{}", contradictory):
            with self.subTest(broken=broken):
                self.assertEqual(self.round(codex=broken)[:2], ("ERROR", ""))
        self.assertEqual(self.round(claude=BLOCKED, codex=BAD)[:2], ("BLOCKED", ""))

    def test_fix_budgets_end_the_loop(self):
        self.assertEqual(self.round(claude=BAD, fixer="none")[:2], ("REVISE", ""))
        self.assertEqual(self.round(claude=BAD, previous=loop.MAX_FIXES_PER_PR)[:2], ("REVISE", ""))

    def test_summary_does_not_notify_people(self):
        self.assertNotIn("@someone", self.round(claude=BAD)[2])


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = ROOT / ".github/workflows"
        self.main = yaml.safe_load((folder / "claudex.yml").read_text(encoding="utf-8"))["jobs"]
        self.round = yaml.safe_load((folder / "claudex-round.yml").read_text(encoding="utf-8"))["jobs"]

    def test_last_round_cannot_fix(self):
        fixers = [self.main[f"round{n}"]["with"]["fixer"] for n in (1, 2, 3)]
        self.assertEqual(fixers, ["claude", "codex", "none"])

    def test_only_push_can_write_and_it_sees_no_api_key(self):
        writers = [name for name, job in self.round.items() if job["permissions"].get("contents") == "write"]
        self.assertEqual(writers, ["push"])
        self.assertNotIn("secrets.", json.dumps(self.round["push"]))
        self.assertNotIn("secrets.", json.dumps(self.round["tests"]))

    def test_actions_are_pinned_to_commits(self):
        for name, job in self.round.items():
            for step in job["steps"]:
                if "uses" in step:
                    self.assertRegex(step["uses"], r"@[0-9a-f]{40}$", name)


if __name__ == "__main__":
    unittest.main()
