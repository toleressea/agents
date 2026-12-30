import contextlib
import io
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import daily
from daily import check, claim, load_config, newest, outside

ME = {"login": "me"}


def decide(fixed=(), duplicates=(), **other):
    """A review result. `other` maps a decision to its issue numbers."""
    rows = [(n, "fixed", {}) for n in fixed]
    rows += [(d["number"], "duplicate", {"of": d["of"]}) for d in duplicates]
    rows += [(n, decision, {}) for decision, ns in other.items() for n in ns]
    return {
        "title": "fix(tol): a rule",
        "body": "What changed.",
        "decisions": [
            {"number": n, "decision": d, "reason": f"why\n{n}", **of}
            for n, d, of in rows
        ],
    }


def issue(number, created, *comments):
    return {
        "number": number,
        "title": "t",
        "body": "b",
        "createdAt": created,
        "comments": [
            {"author": author, "createdAt": at, "body": "c"} for author, at in comments
        ],
    }


class DailyTest(unittest.TestCase):
    def test_claim_succeeds_once_a_day(self):
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "lessons"
            self.assertTrue(claim(state, "2026-01-01"))
            self.assertFalse(claim(state, "2026-01-01"))
            self.assertTrue(claim(state, "2026-01-02"))

    def test_check_refuses_unknown_numbers_and_chains(self):
        result = {
            "fixed": [1, 2, 99],
            "duplicates": [
                {"number": 2, "of": 1},
                {"number": 3, "of": 2},  # chain: 2 is being closed
                {"number": 4, "of": 4},
                {"number": 99, "of": 1},
            ],
        }
        with self.assertRaises(RuntimeError) as e:
            check(decide(**result), {1, 2, 3, 4}, ["x"])
        for part in (
            "#99 was not in the input",
            "#2 has 2 decisions",
            "#99 has 2 decisions",
            "#3 cannot be a duplicate of #2",
            "#4 cannot be a duplicate of #4",
        ):
            self.assertIn(part, str(e.exception))

    def test_check_never_closes_both_sides_of_a_pair(self):
        pair = [{"number": 1, "of": 2}, {"number": 2, "of": 1}]
        with self.assertRaises(RuntimeError):
            check(decide(duplicates=pair), {1, 2}, [])

    def test_check_refuses_each_error_alone(self):
        no_of = decide(fixed=[1], duplicate=[2])
        for result, changed, reason in (
            (decide(fixed=[1]), ["x"], "#2 has no decision"),
            (decide(fixed=[1, 2, 9]), ["x"], "#9 was not in the input"),
            (decide(fixed=[1, 2], covered=[2]), ["x"], "#2 has 2 decisions"),
            (decide([1], [{"number": 2, "of": 9}]), ["x"], "duplicate of #9"),
            (decide([1], [{"number": 2, "of": 2}]), ["x"], "duplicate of #2"),
            (no_of, ["x"], "duplicate of #None"),
            (decide(fixed=[1, 2]), [], "no file changed"),
            (decide(fixed=[1], skipped=[2]), ["x"], "unknown decision skipped"),
        ):
            with self.assertRaises(RuntimeError) as e:
                check(result, {1, 2}, changed)
            self.assertIn(reason, str(e.exception))

    def test_check_accepts_one_decision_for_each_issue(self):
        result = decide(
            [1], [{"number": 2, "of": 1}], covered=[3], declined=[4], needs_person=[5]
        )
        self.assertEqual(check(result, {1, 2, 3, 4, 5}, ["x"]), ([1], {2: 1}))

    def test_outside_finds_every_path_a_review_may_not_change(self):
        good = [
            "README.md",
            "docs/lessons.md",
            "plugins/tol/commands/x.md",
            "plugins/tol/skills/lessons/SKILL.md",
            "plugins/tol/skills/review/config.toml",
        ]
        bad = [
            "plugins/tol/hooks/hooks.json",
            "plugins/tol/bin/layers.py",
            "plugins/tol/.claude-plugin/plugin.json",
            ".claude-plugin/marketplace.json",
            ".github/workflows/ci.yml",
            "global/CLAUDE.md",
            "README.md.py",
            "plugins/tol/skills/lessons/scripts",
            "plugins/tol/skills/lessons/scripts/daily.py",
            "Plugins/Tol/Skills/Lessons/Scripts/new.py",
            "plugins/tol/skills/lessons/CONFIG.toml",
        ]
        self.assertEqual(outside(good + bad), bad)

    def test_newest_counts_only_my_comments(self):
        old, new, later = "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "2026-01-03"
        self.assertEqual(newest([], "me"), "")
        self.assertEqual(newest([issue(1, old), issue(2, new)], "me"), new)
        commented = issue(1, old, (ME, new), ({"login": "x"}, later), (None, later))
        self.assertEqual(newest([commented], "me"), new)

    def test_shipped_config_is_valid(self):
        self.assertEqual(load_config()["label"], "lesson")


class RunTest(unittest.TestCase):
    """A whole run on local git repos, with fakes for gh and claude."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / ".agents" / "lessons"
        self.state.mkdir(parents=True)
        self.seen, self.failed = self.state / "seen-at", self.state / "failed"
        env = {"HOME": tmp.name, "USERPROFILE": tmp.name}
        for who in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{who}_NAME": "t", f"GIT_{who}_EMAIL": "t@example.com"}
        for patch in (
            mock.patch.dict(os.environ, env),
            mock.patch.multiple(
                daily, STATE=self.state, SEEN=self.seen, FAILED=self.failed
            ),
            mock.patch.object(daily, "sh", self.sh),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop(daily.CHILD, None)

        self.origin = self.home / "origin.git"
        work = self.home / "work"
        for path in ("docs/a.md", "plugins/tol/hooks/hooks.json"):
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            (work / path).write_text("a long enough line to detect a rename\n" * 5)
        for cmd in (
            ["init", "-q", "-b", "main"],
            ["add", "--all"],
            ["commit", "-q", "-m", "x"],
            ["clone", "-q", "--bare", str(work), str(self.origin)],
        ):
            subprocess.run(["git", *cmd], cwd=work, check=True)

        self.calls = []
        self.permission = "ADMIN"
        self.issues = [issue(1, "2026-01-01T00:00:00Z")]
        self.result = decide(fixed=[1])
        self.edit = lambda clone: (clone / "docs/a.md").write_text("new")

    real_sh = staticmethod(daily.sh)

    def sh(self, *cmd, **kw):
        self.calls.append((cmd, kw))
        if cmd[0] == "git":
            github = "https://github.com/toleressea/agents.git"
            return self.real_sh(
                *(str(self.origin) if c == github else c for c in cmd), **kw
            )
        if cmd[1] == "-p":
            self.edit(kw["cwd"])
            return json.dumps({"structured_output": self.result})
        return {
            ("repo", "view"): json.dumps(
                {
                    "viewerPermission": self.permission,
                    "defaultBranchRef": {"name": "main"},
                }
            ),
            ("pr", "list"): "[]",
            ("api", "user"): "me",
            ("issue", "list"): json.dumps(self.issues),
            ("pr", "create"): "https://example.com/pr/1",
            ("issue", "close"): "",
        }[cmd[1:3]]

    def called(self, *start):
        return [c for c in self.calls if start in (c[0][1:3], c[0][1:2])]

    def test_opens_a_pr_with_the_decisions_and_saves_the_time(self):
        self.issues.append(issue(2, "2026-01-02T00:00:00Z"))
        self.result = decide([1], [{"number": 2, "of": 1}])
        self.assertIn("https://example.com/pr/1", daily.run_and_record())
        body = self.called("pr", "create")[0][1]["input"]
        self.assertIn("- #1: fixed. why 1\n- #2: duplicate of #1. why 2\n", body)
        self.assertIn("Closes #1", body)
        self.assertEqual(len(self.called("issue", "close")), 1)
        self.assertEqual(self.seen.read_text(), "2026-01-02T00:00:00Z")
        self.assertFalse(self.failed.exists())
        prompt, tools = self.called("-p")[0][1]["input"], self.called("-p")[0][0]
        for path in daily.ALLOWED + daily.GUARDED:
            self.assertIn(path, prompt)
        self.assertEqual(tools[tools.index("--tools") + 1], "Read,Edit,Write,Glob,Grep")

    def test_refuses_a_rename_out_of_hooks_before_the_commit(self):
        self.edit = lambda clone: (clone / "plugins/tol/hooks/hooks.json").rename(
            clone / "docs/hooks.json"
        )
        with self.assertRaisesRegex(RuntimeError, "plugins/tol/hooks/hooks.json"):
            daily.run_and_record()
        self.assertEqual(self.called("commit") + self.called("push"), [])
        self.assertEqual(self.called("pr", "create"), [])
        self.assertIn("refused the review", self.failed.read_text())
        self.assertFalse(self.seen.exists())

    def test_a_result_without_changes_makes_no_pr(self):
        self.edit = lambda clone: None
        self.result = decide(covered=[1])
        self.assertIn("no PR", daily.run_and_record())
        self.assertEqual(self.called("pr", "create"), [])
        self.assertTrue(self.seen.exists())

    def test_starts_only_on_new_evidence_from_me(self):
        at = "2026-01-01T00:00:00Z"
        self.seen.write_text(at)
        self.assertEqual(daily.run_and_record(), "no new lessons")
        self.issues = [issue(1, at, ({"login": "x"}, "2026-01-05T00:00:00Z"))]
        self.assertEqual(daily.run_and_record(), "no new lessons")
        self.assertEqual(self.called("-p"), [])
        self.issues = [issue(1, at, (ME, "2026-01-04T00:00:00Z"))]
        self.assertIn("pr/1", daily.run_and_record())
        self.assertEqual(self.seen.read_text(), "2026-01-04T00:00:00Z")

    def test_a_failure_before_the_access_check_needs_an_earlier_review(self):
        with mock.patch.object(daily, "sh", side_effect=OSError("no gh")):
            with self.assertRaises(OSError):
                daily.run_and_record()
            self.assertFalse(self.failed.exists())
            self.seen.write_text("2026")
            with self.assertRaises(OSError):
                daily.run_and_record()
        self.assertIn("no gh", self.failed.read_text())

    def test_without_access_nothing_is_written(self):
        self.permission = "READ"
        self.assertIn("no push access", daily.run_and_record())
        self.assertEqual(list(self.state.iterdir()), [])

    def test_a_run_that_is_cut_off_leaves_its_line(self):
        def cut(clone):
            raise KeyboardInterrupt

        self.edit = cut
        with self.assertRaises(KeyboardInterrupt):
            daily.run_and_record()
        self.assertTrue(self.failed.read_text().endswith(daily.UNFINISHED))

    def hook(self):
        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            mock.patch.object(daily.subprocess, "Popen") as popen,
        ):
            daily.hook()
        self.started = popen.called
        return out.getvalue()

    def test_the_hook_shows_a_failure_once_and_still_starts_the_run(self):
        self.failed.write_text("2026-01-01 09:00 RuntimeError: é", encoding="utf-8")
        shown = json.loads(self.hook())
        self.assertTrue(self.started)
        self.assertIn("RuntimeError: é", shown["systemMessage"])
        self.assertEqual(
            shown["hookSpecificOutput"],
            {
                "hookEventName": "SessionStart",
                "additionalContext": shown["systemMessage"],
            },
        )
        self.assertEqual(self.hook(), "")
        self.assertFalse(self.started)

    def test_the_hook_leaves_a_run_that_may_still_work(self):
        self.failed.write_text(f"2026-01-01 09:00 {daily.UNFINISHED}")
        self.assertEqual(self.hook(), "")
        self.assertTrue(self.failed.exists())
        old = time.time() - 3700
        os.utime(self.failed, (old, old))
        self.assertIn("did not finish", self.hook())
        self.assertFalse(self.failed.exists())

    def test_the_hook_is_silent_inside_a_run(self):
        self.failed.write_text("x")
        with mock.patch.dict(os.environ, {daily.CHILD: "1"}):
            self.assertEqual(self.hook(), "")
        self.assertFalse(self.started)


if __name__ == "__main__":
    unittest.main()
