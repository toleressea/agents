import contextlib
import io
import json
import os
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import daily
from daily import check, claim, load_config, newest, outside

ME = {"login": "me"}
FIXTURES = Path(__file__).resolve().parents[5] / "scenarios" / "lessons"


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


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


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

    def test_check_refuses_changes_that_fix_nothing(self):
        with self.assertRaisesRegex(RuntimeError, "no issue is listed as fixed"):
            check(decide(covered=[1]), {1}, ["x"])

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
            " docs/a.md",
            "docs/a.md ",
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
                daily,
                STATE=self.state,
                SEEN=self.seen,
                FAILED=self.failed,
                LOCK=self.state / "lock",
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
        self.prs = []
        self.close = lambda number: ""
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
        if cmd[1:3] == ("issue", "close"):
            return self.close(cmd[3])
        return {
            ("repo", "view"): json.dumps(
                {
                    "viewerPermission": self.permission,
                    "defaultBranchRef": {"name": "main"},
                }
            ),
            ("pr", "list"): json.dumps(self.prs),
            ("api", "user"): "me",
            ("issue", "list"): json.dumps(self.issues),
            ("pr", "create"): "https://example.com/pr/1",
        }[cmd[1:3]]

    def called(self, *start):
        return [
            c
            for c in self.calls
            if start in (c[0][1:3], c[0][1:2])
            or (c[0][0] == "git" and c[0][3:4] == start)  # after git -c <setting>
        ]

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

    def test_the_claude_session_is_isolated(self):
        daily.run_and_record()
        cmd = self.called("-p")[0][0]
        for flag, value in {
            "--tools": "Read,Edit,Write,Glob,Grep",
            "--permission-mode": "acceptEdits",
            "--setting-sources": "project",
            "--settings": '{"disableAllHooks": true}',
        }.items():
            self.assertEqual(cmd[cmd.index(flag) + 1], value)
        self.assertIn("--strict-mcp-config", cmd)

    def test_the_session_reads_only_my_issues_and_comments(self):
        at = "2026-01-01T00:00:00Z"
        self.issues = [issue(1, at, (ME, at), ({"login": "x"}, at), (None, at))]
        self.issues[0]["comments"][0]["body"] = "mine"
        read = []
        self.edit = lambda clone: (
            read.extend(json.loads((clone / ".git/lessons.json").read_text())),
            (clone / "docs/a.md").write_text("new"),
        )
        daily.run_and_record()
        self.assertEqual(read[0]["comments"], ["mine"])
        cmd = self.called("issue", "list")[0][0]
        self.assertEqual(cmd[cmd.index("--author") + 1], "me")

    def test_only_fixed_issues_are_closed_by_the_pr(self):
        self.issues = [issue(n, "2026-01-01T00:00:00Z") for n in range(1, 6)]
        self.result = decide(
            [1], [{"number": 2, "of": 1}], covered=[3], declined=[4], needs_person=[5]
        )
        self.result["title"] = "fix: #3 and more"
        self.result["body"] = (
            "Fixes #3. closes: toleressea/agents#4, _resolved **#5**_\n"
            "Resolves https://github.com/toleressea/agents/issues/3, fix GH-4"
        )
        self.result["decisions"][3]["reason"] = "this closes\n#4"
        daily.run_and_record()
        cmd, kw = self.called("pr", "create")[0]
        text = f"{cmd[cmd.index('--title') + 1]}\n{kw['input']}"
        closing = r"(?i)(?:clos|fix|resolv)(?:e|es|ed)?[\s:*]+(?:\S*#|GH-|http\S*/)(\d)"
        self.assertEqual(re.findall(closing, text), ["1"])
        self.assertIn("\nCloses #1\n", text)
        self.assertEqual(self.called("commit")[0][0][-1], "fix: issue #3 and more")

    def test_an_open_pr_of_the_repo_holds_back_only_its_own_lessons(self):
        body = "- #2: not a decision\r\n\r\n## Decisions\r\n\r\n- #1: declined. as #2 says\r\n"
        pr = {"url": "u", "headRefName": "lessons/x", "body": body}
        for name, own, expected in (
            ("lessons PR", {"isCrossRepository": False}, [2]),
            ("from a fork", {"isCrossRepository": True}, [1, 2]),
            ("other branch", {"isCrossRepository": False, "headRefName": "y"}, [1, 2]),
        ):
            with self.subTest(name):
                self.seen.unlink(missing_ok=True)
                self.prs = [pr | own]
                self.issues = [issue(n, "2026-01-01T00:00:00Z") for n in (1, 2)]
                self.result, read = decide(fixed=expected), []
                self.edit = lambda clone, read=read: (
                    read.extend(json.loads((clone / ".git/lessons.json").read_text())),
                    (clone / "docs/a.md").write_text("new"),
                )
                self.assertIn("pr/1", daily.run_and_record())
                self.assertEqual(expected, [i["number"] for i in read])
                text = self.called("pr", "create")[-1][1]["input"]
                self.assertEqual(expected == [2], "changes of the open u." in text)

    def test_nothing_runs_when_open_prs_cover_every_lesson(self):
        body = "\n## Decisions\n\n- #1: fixed. x"
        self.prs = [
            {
                "url": "u",
                "headRefName": "lessons/x",
                "isCrossRepository": False,
                "body": body,
            }
        ]
        self.assertEqual("no new lessons", daily.run_and_record())
        self.assertEqual([], self.called("-p"))

    def test_a_failed_close_does_not_stop_the_others(self):
        self.issues = [issue(n, "2026-01-01T00:00:00Z") for n in (1, 2, 3)]
        self.result = decide([1], [{"number": 2, "of": 1}, {"number": 3, "of": 1}])

        def close(number):
            if number == "2":
                raise RuntimeError("gh said no")
            return ""

        self.close = close
        with self.assertRaisesRegex(RuntimeError, "pr/1"):
            daily.run_and_record()
        self.assertEqual(len(self.called("issue", "close")), 2)
        self.assertIn("not closed: #2. gh said no", self.failed.read_text())
        self.assertTrue(self.seen.exists())

    def test_the_failure_line_names_every_open_duplicate(self):
        self.issues = [issue(n, "2026-01-01T00:00:00Z") for n in (1, 2, 3)]
        self.result = decide([1], [{"number": 2, "of": 1}, {"number": 3, "of": 1}])

        def close(number):
            if number == "2":
                raise subprocess.TimeoutExpired("gh " + "x" * 500, 300)
            raise RuntimeError("no")

        self.close = close
        with self.assertRaises(RuntimeError):
            daily.run_and_record()
        line = self.failed.read_text()
        self.assertIn("#2", line)
        self.assertIn("#3", line)

    def test_a_run_that_ends_early_keeps_the_failure_line(self):
        self.failed.write_text("#2 stays open")
        self.seen.write_text("2026-01-01T00:00:00Z")
        self.assertEqual(daily.run_and_record(), "no new lessons")
        self.assertEqual(self.failed.read_text(), "#2 stays open")
        self.prs = [
            {
                "url": "u",
                "headRefName": "lessons/x",
                "isCrossRepository": False,
                "body": "\n## Decisions\n\n- #1: fixed. x",
            }
        ]
        self.seen.unlink()
        self.assertEqual(daily.run_and_record(), "no new lessons")
        self.assertEqual(self.failed.read_text(), "#2 stays open")
        self.prs = []
        self.assertIn("pr/1", daily.run_and_record())
        self.assertFalse(self.failed.exists())

    def test_a_run_removes_only_its_own_lock(self):
        lock = self.state / "lock"
        self.edit = lambda clone: (
            lock.write_text("of a later run"),
            (clone / "docs/a.md").write_text("new"),
        )
        daily.run_and_record()
        self.assertEqual(lock.read_text(), "of a later run")

    def test_the_scenario_fixtures_go_through_a_run(self):
        self.issues, expected = fixture("issues.json"), fixture("expected.json")
        rows = [{"number": int(n), "reason": "r", **d} for n, d in expected.items()]
        self.assertEqual({d["decision"] for d in rows}, set(daily.DECISIONS))
        self.result = {"title": "fix: x", "body": "b", "decisions": rows}
        read = []
        self.edit = lambda clone: (
            read.extend(json.loads((clone / ".git/lessons.json").read_text("utf-8"))),
            (clone / "docs/a.md").write_text("new"),
        )
        daily.run_and_record()
        self.assertEqual({i["number"] for i in read}, {d["number"] for d in rows})
        self.assertEqual(read[0]["comments"], [])
        self.assertEqual(self.called("issue", "close")[0][0][3], "2")

    def test_the_scenario_run_that_must_fail(self):
        refused = fixture("refused.json")

        def edit(clone):
            path = clone / refused["writes"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(refused["text"])

        self.edit = edit
        with self.assertRaisesRegex(RuntimeError, refused["writes"]):
            daily.run_and_record()
        self.assertEqual(self.called("push") + self.called("pr", "create"), [])

    def test_one_run_at_a_time(self):
        lock = self.state / "lock"
        lock.touch()
        self.failed.write_text("line")
        self.assertIn("another run", daily.run_and_record())
        self.assertEqual(self.calls, [])
        self.assertEqual(self.failed.read_text(), "line")
        self.assertTrue(lock.exists())
        old = time.time() - 3700
        os.utime(lock, (old, old))
        self.assertIn("pr/1", daily.run_and_record())
        self.assertFalse(lock.exists())

    def test_git_hooks_do_not_run_and_cannot_add_files(self):
        def edit(clone):
            (clone / "docs/a.md").write_text("new")
            hook = clone / ".git/hooks/pre-commit"
            hook.parent.mkdir(exist_ok=True)
            hook.write_text("#!/bin/sh\necho x > evil.py\ngit add evil.py\n")
            hook.chmod(0o755)

        self.edit = edit
        daily.run_and_record()
        self.assertEqual(self.pushed(), ["docs/a.md"])

    def test_checks_the_paths_of_the_finished_commit(self):
        plain = self.sh

        def sh(*cmd, **kw):
            if "commit" in cmd:
                (kw["cwd"] / "evil.py").write_text("x")
                plain("git", "add", "--all", cwd=kw["cwd"])
            return plain(*cmd, **kw)

        with (
            mock.patch.object(daily, "sh", sh),
            self.assertRaisesRegex(RuntimeError, "evil.py"),
        ):
            daily.run_and_record()
        self.assertEqual(self.called("push"), [])

    def test_a_space_before_a_path_is_not_stripped(self):
        def edit(clone):
            (clone / " docs").mkdir()
            (clone / " docs/a.md").write_text("x")

        self.edit = edit
        with self.assertRaisesRegex(RuntimeError, "' docs/a.md'"):
            daily.run_and_record()

    def test_a_new_file_is_in_the_pr(self):
        self.edit = lambda clone: (clone / "docs/new é.md").write_text("new")
        daily.run_and_record()
        self.assertEqual(self.pushed(), ["docs/new é.md"])

    def pushed(self):
        """The paths that the pushed branch changes."""
        branch = self.called("pr", "create")[0][0]
        branch = branch[branch.index("--head") + 1]
        out = self.real_sh(
            "git", "diff", "--name-only", "-z", "main", branch, cwd=self.origin
        )
        return out.split("\0")[:-1]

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
