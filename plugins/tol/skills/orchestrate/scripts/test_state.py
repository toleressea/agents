import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import state

FLOW = ["requirements", "design", "implement", "review", "test"]
ITEM = {
    "id": "export",
    "title": "Export",
    "kind": "change",
    "level": "standard",
    "level_why": "two callers",
    "phase": "requirements",
    "skipped": ["design"],
    "acceptance": [{"text": "a file downloads"}],
}
CHECK = {
    "ac": "AC1",
    "title": "AC1 download",
    "oracle": "the request",
    "status": "verified",
    "evidence": "seen",
}
GAP = {
    "title": "other caller",
    "status": "not_verified",
    "reason": "no data",
    "tier": "MUST",
}
FINDING = {"text": "wrong sum", "cause": "change", "action": "fixed"}
LENS = {"name": "correctness", "result": "none", "files": ["a.py"]}
REVIEW = {"round": 1, "scope": "item", "result": "done", "lenses": [LENS]}
STAGE = {
    "name": "unit",
    "result": "pass",
    "command": "pytest",
    "ran": 2,
    "line": "2 passed",
}
TEST = {"round": 1, "result": "pass", "stages": [STAGE], "checks": [CHECK]}
COMMIT = {"sha": "c1", "subject": "x"}
OLD = {
    "run": "old",
    "session": "",
    "repo": "r",
    "base": "main",
    "flow": FLOW,
    "scope": "s",
    "agreed": "",
    "summary": "",
    "updated": "",
    "questions": [
        {
            "at": "",
            "question": "Total row?",
            "blocking": "export",
            "status": "answered",
            "answer": "no",
        }
    ],
    "items": [
        {
            "id": "export",
            "title": "Export",
            "phase": "ready",
            "skipped": ["design"],
            "now": "",
            "acceptance": ["one", "two"],
            "decisions": [],
            "commits": [],
            "reviews": [{"round": 1, "note": "", "findings": []}],
            "tests": [
                {
                    "round": 1,
                    "checks": [
                        {"title": "one", "status": "verified", "evidence": "é"},
                        {"title": "two", "status": "pending", "evidence": ""},
                    ],
                }
            ],
            "open": [],
        }
    ],
}


class StateTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name) / "my run"
        self.file = self.run_dir / "state.json"
        self.input = Path(temp.name) / "in.json"

    def call(self, command, *target, value=None):
        """Exit code and everything printed."""
        args = [command, str(self.run_dir), *target]
        if value is not None:
            data = value if isinstance(value, bytes) else json.dumps(value).encode()
            self.input.write_bytes(data)
            args.append(str(self.input))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = state.main(args)
        return code, out.getvalue()

    def ok(self, command, *target, value=None):
        code, out = self.call(command, *target, value=value)
        self.assertEqual(code, 0, out)
        return out

    def refused(self, *words, args, value=None):
        before = self.file.read_bytes()
        code, out = self.call(*args, value=value)
        self.assertEqual(code, 1, out)
        for word in words:
            self.assertIn(word, out)
        self.assertEqual(self.file.read_bytes(), before)
        names = {p.name for p in self.run_dir.iterdir()}
        self.assertLessEqual(names, {"state.json", "state.json.lock"})
        return out

    def start(self, phase="implement", **item):
        """A new run with one item that went through its phases up to `phase`."""
        value = {"repo": str(self.input.parent), "base": "main"}
        self.ok("init", value=value | {"flow": FLOW, "scope": "do it"})
        if item.get("level") == "deep":
            item = {"skipped": []} | item
        self.ok("append", "run", value={"items": [ITEM | item]})
        for name in FLOW[1 : FLOW.index(phase) + 1]:
            if name not in self.item()["skipped"]:
                self.ok("set", "export", value={"phase": name})

    def add(self, **lists):
        return self.ok("append", "export", value=lists)

    def data(self):
        return json.loads(self.file.read_bytes())

    def item(self):
        return self.data()["items"][0]

    def answered(self, words="yes", approves=""):
        value = {"question": "Go?", "items": ["export"], "approves": approves}
        name = self.ok("ask", value=value).strip()
        self.ok("answer", name, value={"answer": words})
        return name

    def finish(self, checks=(CHECK,), **review):
        self.add(reviews=[REVIEW | review])
        failed = any(c["status"] == "failed" for c in checks)
        result = "fail" if failed else "pass"
        self.add(tests=[TEST | {"result": result, "checks": list(checks)}])

    def ready(self, *missing):
        """Try to finish the item. `missing` is what the refusal must name."""
        for phase in ("review", "test"):
            self.ok("set", "export", value={"phase": phase})
        args, value = ("set", "export"), {"phase": "ready"}
        if missing:
            return self.refused(*missing, args=args, value=value)
        out = self.ok(*args, value=value)
        self.assertEqual(self.call("check"), (0, "ok\n"))
        return out

    # commands

    def test_init_fills_the_record_and_refuses_a_second_one(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "abc"}):
            self.start()
        got = self.data()
        self.assertEqual((got["run"], got["session"]), ("my run", "abc"))
        self.assertTrue(got["updated"])
        self.assertEqual(self.item()["acceptance"][0]["id"], "AC1")
        self.assertEqual(self.item()["blocked_on"], "")
        self.assertEqual(self.call("check"), (0, "ok\n"))
        value = {
            "repo": str(self.input.parent),
            "base": "main",
            "flow": FLOW,
            "scope": "x",
        }
        self.refused("exists", args=["init"], value=value)

    def test_init_needs_every_field(self):
        code, out = self.call("init", value={"repo": "r"})
        self.assertEqual(code, 1)
        self.assertIn("base: is missing", out)
        value = {"repo": "my repo", "base": "main", "flow": FLOW, "scope": "x"}
        self.assertIn("absolute path", self.call("init", value=value)[1])
        self.assertFalse(self.run_dir.exists())

    def test_set_prints_the_old_and_the_new_value(self):
        self.start()
        out = self.ok("set", "export", value={"phase": "review"})
        self.assertIn('phase: "implement" -> "review"', out)
        self.ok("set", "export/AC1", value={"text": "two files download"})
        self.assertEqual(self.item()["acceptance"][0]["text"], "two files download")
        self.ok("set", "run", value={"summary": "going"})
        self.assertEqual(self.data()["summary"], "going")

    def test_wrong_input_is_refused_with_the_allowed_values(self):
        self.start()
        for command, target, value, *words in (
            ("set", "export", {"risk": "x"}, "risk: unknown field", "level_why"),
            ("set", "export", {"kind": "feature"}, '"feature"', "change | bug"),
            ("set", "export", {"phase": "deploy"}, "deploy", "implement | review"),
            ("set", "export", {"title": 5}, "title: needs text"),
            ("set", "export", {"tests": []}, "takes `append`"),
            ("set", "run", {"questions": []}, "takes `ask`"),
            ("set", "export", {"id": "x"}, "cannot be changed"),
            ("set", "export", [], "needs a JSON object"),
            ("set", "nope", {"title": "x"}, "Items: export"),
            ("set", "export/F9", {"action": "fixed"}, "no entry F9"),
            ("set", "export", {"now": "building"}, "set agent"),
            ("set", "export", {"now": "x", "agent": ""}, "id of the agent"),
            ("set", "export", {"skipped": ["test"]}, "test cannot be skipped"),
            ("set", "export", {"approved_result": "Q1"}, "needs an answered question"),
            ("append", "export", {"title": "x"}, "title: unknown field"),
            ("append", "export", {"commits": "x"}, "needs a list"),
            ("append", "export", {"commits": ["x"]}, "object with sha, subject"),
            ("append", "export/AC1", {"text": "x"}, "has no lists"),
            ("append", "run", {"questions": [{}]}, "unknown field"),
            ("append", "run", {"items": [ITEM]}, "used twice"),
            ("append", "run", {"items": [ITEM | {"id": "a/b"}]}, "use letters"),
        ):
            with self.subTest(target=target, value=value):
                self.refused(*words, args=[command, target], value=value)

    def test_input_is_data_and_never_code(self):
        # a helper that ran free code on the record crashed on an overwritten variable
        self.start()
        self.refused("not JSON", args=["set", "run"], value=b's["summary"] = "x"')
        text = 's = None; __import__("os") {} %s "é" \\'
        self.ok("set", "run", value={"summary": text})
        self.assertEqual(self.data()["summary"], text)

    def test_byte_order_mark_and_accents(self):
        self.start()
        value = "\ufeff" + '{"summary": "Café"}'
        self.ok("set", "run", value=value.encode("utf-8"))
        self.assertIn("Café".encode(), self.file.read_bytes())
        self.refused(
            "UTF-8", args=["set", "run"], value='{"summary": "é"}'.encode("cp1252")
        )

    def test_ids_go_on_and_old_entries_stay(self):
        self.start()
        first = REVIEW | {"findings": [FINDING, FINDING]}
        self.assertIn("F2", self.ok("append", "export", value={"reviews": [first]}))
        out = self.ok(
            "append",
            "export",
            value={
                "reviews": [REVIEW | {"round": 2, "findings": [FINDING]}],
                "acceptance": [{"text": "it opens"}],
            },
        )
        self.assertIn("F3", out)
        self.assertIn("AC2", out)
        self.assertEqual(len(self.item()["reviews"][0]["findings"]), 2)
        self.ok("set", "export/F3", value={"action": "skipped", "note": "no use"})
        self.assertEqual(self.item()["reviews"][1]["findings"][0]["note"], "no use")

    def test_one_answer_frees_two_items(self):
        self.start()
        self.ok("append", "run", value={"items": [ITEM | {"id": "import"}]})
        question = {
            "question": "Which format?",
            "items": ["export", "import"],
            "options": [
                {"choice": "csv", "shows": "one table"},
                {"choice": "xlsx", "shows": "one sheet per month"},
            ],
        }
        bad = question | {"recommended": "pdf"}
        self.refused("one of the choices", args=["ask"], value=bad)
        self.refused("no item x", args=["ask"], value={"question": "?", "items": ["x"]})
        out = self.ok("ask", value=question | {"recommended": "csv"})
        self.assertEqual(out, "Q1\n")
        self.finish()
        self.ready("Q1: ready: the question is open")
        self.refused("answer: is empty", args=["answer", "Q1"], value={"answer": " "})
        out = self.ok("answer", "Q1", value={"answer": "csv"})
        self.assertIn("export, import", out)
        self.ready()
        again = {"answer": "xlsx"}
        self.refused("already answered", args=["answer", "Q1"], value=again)

    # ready

    def test_ready_lists_everything_that_is_missing(self):
        self.start(kind="bug", blocked_on="a device")
        self.ready(
            "AC1: ready: no check", "no finished review", "base_proof", "blocked_on"
        )

    def test_ready_uses_the_last_check(self):
        self.start()
        failed = CHECK | {"status": "failed"}
        self.finish(checks=[failed])
        self.ready("AC1: ready: failed", "a failed test round needs a pass")
        self.add(tests=[TEST])
        self.ready()

    def test_a_later_check_of_the_same_round_hides_no_failure(self):
        self.start()
        self.finish(checks=[CHECK | {"status": "failed", "title": "menu"}, CHECK])
        self.ready("AC1: ready: failed")

    def test_ready_with_gaps(self):
        self.start()
        self.finish(checks=[GAP | {"ac": "AC1", "tier": "COULD"}, GAP])
        self.ready("AC1: ready: not_verified", "other caller: ready: not_verified")
        name = self.answered()
        checks = [GAP | {"ac": "AC1", "accepted": name}, GAP | {"accepted": name}]
        self.add(tests=[TEST | {"checks": checks}])
        self.ready()

    def test_a_should_gap_does_not_block(self):
        self.start()
        self.finish(checks=[CHECK, GAP | {"tier": "SHOULD"}])
        self.ready()

    def test_ready_after_a_failed_round_needs_the_user(self):
        self.start()
        self.finish()
        failed = TEST | {"result": "fail"}
        self.add(tests=[failed])
        self.ready("the last test round is `fail`")
        name = self.answered("that test was broken before")
        # a round where nothing ran does not cancel the failure
        self.add(tests=[TEST | {"result": "not run", "accepted": name}])
        self.ready("a failed test round needs a pass")
        self.add(tests=[failed | {"accepted": name}])
        self.ready()

    def test_ready_needs_closed_findings_and_a_done_review(self):
        self.start()
        self.finish(findings=[FINDING | {"action": "open"}])
        self.ready("F1: ready: the finding is open")
        self.ok("set", "export/F1", value={"action": "fixed"})
        error = REVIEW | {"round": 2, "result": "error"}
        self.ok("append", "export", value={"reviews": [error]})
        self.ready("no finished review of the last commit")
        self.ok("append", "export", value={"reviews": [REVIEW]})
        self.ready()

    def test_ready_bug_needs_its_proof(self):
        self.start(kind="bug")
        self.finish()
        self.ready("a bug needs base_proof")
        value = {"base_proof": {"result": "fails", "exit": 1}}
        self.refused("fails needs line", args=["set", "export"], value=value)
        self.ok(
            "set", "export", value={"base_proof": {"result": "none", "reason": "x"}}
        )
        self.ready()

    def test_ready_needs_an_acceptance_check(self):
        self.start(acceptance=[])
        self.finish(checks=[])
        self.ready("no acceptance check")

    # single entries

    def test_check_and_review_rules(self):
        self.start()
        lens = {"name": "correctness", "result": "error"}
        value = {"reviews": [REVIEW | {"lenses": [lens]}]}
        self.refused("none in error", args=["append", "export"], value=value)
        for change, word in (
            ({"oracle": ""}, "oracle"),
            ({"evidence": ""}, "evidence"),
            ({"ac": "AC7"}, "no acceptance check AC7"),
            ({"status": "pending"}, "verified | failed | not_verified"),
            ({"status": "not_verified"}, "tier"),
            ({"status": "not_verified", "reason": "x", "tier": "WONT"}, "accepted"),
        ):
            with self.subTest(change=change):
                test = TEST | {"checks": [CHECK | change]}
                self.refused(word, args=["append", "export"], value={"tests": [test]})

    def test_stop_after_two_fix_passes_with_a_new_problem(self):
        self.start()
        found = FINDING | {"cause": "fix", "action": "open"}
        fix = REVIEW | {"scope": "fix", "findings": [found]}
        self.assertNotIn("STOP", self.add(commits=[COMMIT], reviews=[fix]))
        rerun = [fix | {"result": "error"}, fix]
        self.assertNotIn("STOP", self.add(reviews=rerun))
        skipped = REVIEW | {"findings": [found | {"action": "skipped"}]}
        second = [COMMIT | {"sha": "c2"}]
        failed = fix | {"result": "error"}
        self.assertNotIn("STOP", self.add(commits=second, reviews=[skipped, failed]))
        change = REVIEW | {"findings": [found | {"cause": "change"}]}
        self.assertNotIn("STOP", self.add(reviews=[change]))
        self.assertIn("STOP", self.add(reviews=[fix]))
        for n in range(1, 8):
            self.ok("set", f"export/F{n}", value={"action": "fixed"})
        self.assertNotIn("STOP", self.add(reviews=[REVIEW]))

    # results belong to a commit and a level

    def test_a_new_commit_needs_a_new_review_and_test(self):
        self.start()
        self.add(commits=[COMMIT])
        self.finish()
        self.ready()
        value = {"commits": [COMMIT | {"sha": "c2"}]}
        self.refused("phase back first", args=["append", "export"], value=value)
        self.ok("set", "export", value={"phase": "implement"})
        self.add(**value)
        self.ready("test round is older", "no finished review of the last commit")
        self.add(reviews=[REVIEW | {"scope": "fix"}], tests=[TEST])
        self.ready()

    def test_an_entry_can_name_its_commit(self):
        self.start()
        self.add(commits=[COMMIT, COMMIT | {"sha": "c2"}])
        value = {"reviews": [REVIEW | {"commit": "c9"}]}
        self.refused("c9 is not in commits", args=["append", "export"], value=value)
        self.add(reviews=[REVIEW | {"commit": "c1"}], tests=[TEST])
        self.ready("no finished review of the last commit")

    def test_a_fix_review_alone_is_not_enough(self):
        self.start()
        self.finish(scope="fix")
        self.ready("no finished review of the whole item")

    def test_a_raise_makes_old_results_too_weak_and_a_lower_level_keeps_them(self):
        self.start(level="light")
        self.finish()
        self.ok("set", "export", value={"level": "standard", "level_why": "callers"})
        self.ready("test round is older", "whole item at this level")
        self.finish()
        name = self.answered(approves="level")
        value = {"level": "light", "level_why": "asked", "level_by": name}
        self.ok("set", "export", value=value)
        self.ready()

    def test_every_earlier_check_is_in_the_last_round(self):
        self.start()
        menu = CHECK | {"title": "AC1 menu"}
        self.finish(checks=[CHECK, menu | {"status": "failed"}])
        self.add(tests=[TEST])
        self.ready("AC1 menu: ready: a check of an earlier test round is missing")
        self.add(tests=[TEST | {"checks": [CHECK, menu]}])
        self.ready()

    def test_an_accepted_failure_keeps_its_status(self):
        self.start()
        failed = CHECK | {"status": "failed"}
        self.finish(checks=[failed])
        name = self.answered("fine for now")
        check = failed | {"accepted": name}
        self.add(tests=[TEST | {"result": "fail", "checks": [check], "accepted": name}])
        self.ready()
        self.assertEqual(self.item()["tests"][-1]["checks"][0]["status"], "failed")

    def test_no_tests_here_needs_the_user(self):
        self.start()
        self.finish()
        none = TEST | {"result": "not run", "stages": []}
        self.add(tests=[none])
        self.ready("the last test round is `not run`")
        self.add(tests=[none | {"accepted": self.answered("no tests here")}])
        self.ready()

    def test_a_phase_is_run_or_skipped(self):
        self.start()
        for phase, missing in (("test", "review"), ("ready", "review, test")):
            value = {"phase": phase}
            self.refused(f"phase: {missing} comes", args=["set", "export"], value=value)
        self.ok("set", "export", value={"phase": "requirements"})
        value = {"phase": "implement", "skipped": []}
        self.refused("phase: design comes", args=["set", "export"], value=value)
        value = {"items": [ITEM | {"id": "x", "phase": "review"}]}
        self.refused("phase: implement comes", args=["append", "run"], value=value)

    def test_rules_that_had_no_test(self):
        self.start()
        lens = [LENS | {"result": "error"}]
        fail = [STAGE | {"result": "fail"}]
        failed = [CHECK | {"status": "failed"}]
        decision = {"what": "x", "by": "user", "question": "Q9"}
        gap = {"title": "x", "status": "not_verified", "tier": "MUST"}
        for command, target, value, word in (
            ("set", "export", {"skipped": ["review"]}, "review cannot be skipped"),
            ("set", "export", {"level_why": " "}, "level_why: is empty"),
            ("set", "export", {"stamp": {}}, "stamp: cannot be changed"),
            ("set", "run", {"run": "x"}, "run: cannot be changed"),
            ("set", "run", {"updated": "x"}, "updated: cannot be changed"),
            ("set", "export", {"base_proof": {"result": "none"}}, "none needs reason"),
            (
                "append",
                "export",
                {"reviews": [REVIEW | {"round": "1"}]},
                "needs a number",
            ),
            (
                "append",
                "export",
                {"reviews": [REVIEW | {"round": True}]},
                "needs a number",
            ),
            (
                "append",
                "export",
                {"reviews": [REVIEW | {"lenses": []}]},
                "done needs the",
            ),
            (
                "append",
                "export",
                {"reviews": [REVIEW | {"lenses": lens}]},
                "done needs",
            ),
            ("append", "export", {"tests": [TEST | {"stages": []}]}, "pass needs"),
            ("append", "export", {"tests": [TEST | {"stages": fail}]}, "pass needs"),
            ("append", "export", {"tests": [TEST | {"checks": failed}]}, "pass needs"),
            (
                "append",
                "export",
                {"tests": [TEST | {"stages": [STAGE | {"ran": 0}]}]},
                "pass needs",
            ),
            (
                "append",
                "export",
                {"tests": [TEST | {"stages": [STAGE, *fail]}]},
                "nothing failed",
            ),
            ("append", "export", {"tests": [TEST | {"checks": [gap]}]}, "reason: is"),
            (
                "append",
                "export",
                {"tests": [TEST | {"checks": [CHECK | {"title": ""}]}]},
                "title: is empty",
            ),
            (
                "append",
                "export",
                {"decisions": [decision]},
                "Q9 is not a question about this item",
            ),
            (
                "append",
                "export",
                {"reviews": [REVIEW | {"findings": [FINDING | {"question": "Q9"}]}]},
                "Q9 is not a question",
            ),
            ("append", "export", {"acceptance": [{"id": "AC1"}]}, "used twice"),
            (
                "append",
                "export",
                {"reviews": [REVIEW | {"findings": [FINDING | {"id": "F1"}] * 2}]},
                "used twice",
            ),
            ("append", "run", {"items": [ITEM | {"id": "run"}]}, "not `run`"),
            ("append", "export", {"commits": [{"subject": "x"}]}, "sha: is empty"),
            (
                "set",
                "export",
                {"base_proof": {"result": "fails", "command": "x", "line": "x"}},
                "fails needs exit",
            ),
            (
                "set",
                "export",
                {"base_proof": {"result": "fails", "exit": 1, "line": "x"}},
                "fails needs command",
            ),
            ("ask", None, {"question": " "}, "question: is empty"),
            ("ask", None, {"question": "?", "approves": "result"}, "exactly one item"),
            ("answer", "Q9", {"answer": "x"}, "no question Q9"),
            ("set", "run", {"summary": "\ud83d"}, "surrogates"),
        ):
            with self.subTest(value=value):
                args = [command, target] if target else [command]
                self.refused(word, args=args, value=value)

    def test_a_check_counts_for_an_acceptance_check_only_through_ac(self):
        self.start()
        self.finish(checks=[CHECK | {"ac": "", "title": "AC1"}])
        self.ready("AC1: ready: no check")

    def test_a_flow_without_review(self):
        self.start()
        self.ok("set", "run", value={"flow": ["requirements", "implement", "test"]})
        self.add(tests=[TEST])
        self.ok("set", "export", value={"phase": "test"})
        self.ok("set", "export", value={"phase": "ready"})

    def test_an_item_without_code_changes_needs_no_review(self):
        self.start(phase="requirements")
        skipped = {"skipped": ["design", "review"]}
        self.refused("review cannot", args=["set", "export"], value=skipped)
        value = {"phase": "test", "skipped": ["design", "implement", "review"]}
        self.ok("set", "export", value=value)
        go = {"phase": "ready"}
        self.refused("AC1: ready: no check", args=["set", "export"], value=go)
        self.add(tests=[TEST])
        self.ok("set", "export", value=go)
        self.ok("set", "export", value={"phase": "test"})
        value = {"commits": [COMMIT]}
        self.refused("review cannot", args=["append", "export"], value=value)
        value = {"skipped": ["design", "implement"]}
        self.ok("set", "export", value=value)
        self.add(commits=[COMMIT], tests=[TEST])
        self.refused("no finished review", args=["set", "export"], value=go)

    def test_an_answer_counts_only_for_its_items(self):
        self.start()
        self.ok("append", "run", value={"items": [ITEM | {"id": "other"}]})
        self.ok("ask", value={"question": "Go?", "items": ["other"]})
        self.ok("ask", value={"question": "Go?"})
        for name in ("Q1", "Q2"):
            self.ok("answer", name, value={"answer": "yes"})
            finding = FINDING | {"question": name}
            for value in (
                {"tests": [TEST | {"accepted": name}]},
                {"tests": [TEST | {"checks": [CHECK | {"accepted": name}]}]},
                {"reviews": [REVIEW | {"findings": [finding]}]},
                {"decisions": [{"what": "x", "by": "user", "question": name}]},
            ):
                with self.subTest(name=name, value=value):
                    args = ["append", "export"]
                    self.refused("question about this item", args=args, value=value)
        self.ok("append", "other", value={"tests": [TEST | {"accepted": "Q1"}]})

    def test_a_renamed_check_names_its_old_title(self):
        self.start()
        self.finish(checks=[CHECK | {"title": "one"}])
        two, three = CHECK | {"title": "two"}, CHECK | {"title": "three", "was": "two"}
        self.add(tests=[TEST | {"checks": [two]}])
        self.ready("one: ready: a check of an earlier test round is missing", "`was`")
        self.add(tests=[TEST | {"checks": [two | {"was": "one"}]}])
        self.add(tests=[TEST | {"checks": [three]}])
        self.ready()

    def test_a_changed_acceptance_check_needs_a_new_test(self):
        self.start()
        self.finish()
        self.ok("set", "export/AC1", value={"text": "two files download"})
        self.ready("the last test round is older")
        self.add(tests=[TEST])
        self.ready()
        value = {"acceptance": [{"text": "it opens"}]}
        self.refused("phase back first", args=["append", "export"], value=value)

    def test_what_makes_an_approval_old(self):
        self.start(phase="design", level="deep")
        for call in (
            ("append", "export", {"acceptance": [{"text": "it opens"}]}),
            ("append", "export", {"commits": [COMMIT]}),
            ("append", "export", {"reviews": [REVIEW]}),
            ("append", "export", {"tests": [TEST]}),
            ("set", "export/AC1", {"text": "two files download"}),
        ):
            with self.subTest(call=call):
                value = {"approved_result": self.answered(approves="result")}
                self.ok("set", "export", value=value)
                self.ok(*call[:2], value=call[2])
                self.refused("asked after", args=["set", "export"], value=value)

    def test_a_read_during_a_write_is_tried_again(self):
        self.start()
        real, tries = Path.read_bytes, [PermissionError] * 3

        def busy(path):
            if path.name == "state.json" and tries:
                raise tries.pop()
            return real(path)

        with (
            mock.patch.object(Path, "read_bytes", busy),
            mock.patch.object(state.time, "sleep"),
        ):
            self.assertEqual(self.call("check"), (0, "ok\n"))
            tries += [PermissionError] * 99
            code, out = self.call("check")
        self.assertEqual(code, 1)
        self.assertIn("held open by another program", out)

    # levels

    def test_level_goes_up_freely_and_down_with_an_answer(self):
        self.start(level="light", phase="requirements", skipped=[])
        up = {"level": "deep"}
        self.refused("level_why", args=["set", "export"], value=up)
        self.ok("set", "export", value=up | {"level_why": "a migration"})
        down = {"level": "light", "level_why": "the user said so"}
        self.refused("level_by: needs", args=["set", "export"], value=down)
        old = self.answered("go")
        self.refused(
            "approves=level", args=["set", "export"], value=down | {"level_by": old}
        )
        self.refused(
            "approves=level", args=["set", "export"], value=down | {"level_by": ""}
        )
        question = {"question": "Lower?", "items": ["export"], "approves": "level"}
        name = self.ok("ask", value=question).strip()
        down["level_by"] = name
        self.refused("approves=level", args=["set", "export"], value=down)
        self.ok("answer", name, value={"answer": "yes, light"})
        self.ok("set", "export", value=down)
        self.ok("set", "export", value=up | {"level_why": "auth"})
        self.refused("asked after", args=["set", "export"], value=down)

    def test_deep_item_needs_both_approvals_and_a_design(self):
        self.start(phase="design", level="deep")
        value = {"skipped": ["design"]}
        self.refused("design cannot be skipped", args=["set", "export"], value=value)
        go = {"phase": "implement"}
        self.refused("approved_approach", args=["set", "export"], value=go)
        other = ITEM | {"id": "other", "skipped": []}
        self.ok("append", "run", value={"items": [other]})
        early = self.answered(approves="approach")
        self.ok("set", "export", value={"design": "spec.md"})
        value = go | {"approved_approach": early}
        self.refused("asked after", args=["set", "export"], value=value)
        value["approved_approach"] = self.answered(approves="approach")
        self.ok("set", "export", value=value)
        for phase in ("review", "test"):
            self.ok("set", "export", value={"phase": phase})
        self.finish()
        self.ready("approved_result")
        value = {"approved_result": value["approved_approach"]}
        self.refused("approves=result", args=["set", "export"], value=value)
        result = {"approved_result": self.answered(approves="result")}
        self.ok("set", "export", value=result)
        # one question serves one item
        self.refused("approves=result", args=["set", "other"], value=result)
        # the user has not seen these results
        self.add(commits=[COMMIT], reviews=[REVIEW], tests=[TEST])
        self.refused("asked after", args=["set", "export"], value=result)
        self.ready("approved_result, asked after")
        self.ok(
            "set", "export", value={"approved_result": self.answered(approves="result")}
        )
        self.ready()

    def test_deep_item_with_a_changed_design_stops(self):
        self.start(phase="design", level="deep")
        self.ok("set", "export", value={"design": "spec.md"})
        name = self.answered(approves="approach")
        go = {"phase": "implement", "approved_approach": name}
        self.ok("set", "export", value=go)
        new = {"design": "spec2.md"}
        self.refused("Go back to design", args=["set", "export"], value=new)
        self.ok("set", "export", value=new | {"phase": "design"})
        for phase in ("implement", "review", "test"):
            item = ITEM | {
                "id": "x",
                "level": "deep",
                "phase": phase,
                "skipped": FLOW[1:],
            }
            value = {"items": [item]}
            self.refused("needs design, and", args=["append", "run"], value=value)

    def test_raised_during_implement_goes_back_to_design(self):
        self.start()
        up = {"level": "deep", "level_why": "a migration"}
        self.refused("Go back to design", args=["set", "export"], value=up)
        self.ok("set", "export", value=up | {"phase": "design", "skipped": []})

    # the file

    def test_a_file_that_changed_is_not_overwritten(self):
        self.start()
        real = state.problems

        def other_writer(record):
            self.file.write_text('{"other": 1}', encoding="utf-8")
            return real(record)

        with mock.patch.object(state, "problems", other_writer):
            code, out = self.call("set", "run", value={"summary": "x"})
        self.assertEqual(code, 1)
        self.assertIn("another program changed", out)
        self.assertEqual(self.data(), {"other": 1})

    def test_replace_is_tried_again_while_the_file_is_open(self):
        self.start()
        tries = [PermissionError, PermissionError]
        real = os.replace

        def busy(*args):
            if tries:
                raise tries.pop()
            real(*args)

        with (
            mock.patch.object(state.os, "replace", busy),
            mock.patch.object(state.time, "sleep"),
        ):
            self.ok("set", "run", value={"summary": "x"})
        with (
            mock.patch.object(state.os, "replace", side_effect=PermissionError),
            mock.patch.object(state.time, "sleep"),
        ):
            self.refused("held open", args=["set", "run"], value={"summary": "y"})

    def old_record(self, change=lambda record: None):
        record = json.loads(json.dumps(OLD))
        change(record)
        self.run_dir.mkdir(exist_ok=True)
        self.file.write_text(json.dumps(record), encoding="utf-8")

    def test_old_record_is_reported_and_not_changed(self):
        def with_risk(record):
            record["items"][0] |= {"risk": "high", "risk_why": "x", "gates": []}

        for change, word in ((lambda r: None, "blocking"), (with_risk, "risk_why")):
            self.old_record(change)
            out = self.refused(word, "missing", args=["check"])
            self.assertIn("2x items[].acceptance[]: needs an object", out)
            self.assertIn('"pending" is not allowed', out)

    def test_old_record_can_be_edited_but_not_made_worse(self):
        self.old_record()
        self.ok("set", "export", value={"summary": "é"})
        self.ok("append", "export", value={"decisions": [{"what": "x", "by": "user"}]})
        test = {"round": 2, "result": "pass", "checks": [CHECK | {"status": "pending"}]}
        self.refused("pending", args=["append", "export"], value={"tests": [test]})
        # a second problem like one that the record has
        self.ok("set", "export", value={"phase": "test"})
        value = {"tests": [{"round": 2, "result": "pass", "stages": [STAGE]}]}
        self.ok("append", "export", value=value)
        value["tests"][0]["checks"] = [
            CHECK | {"ac": "", "title": "two", "status": "pending"}
        ]
        self.refused("two", args=["append", "export"], value=value)
        self.assertEqual(self.ok("ask", value={"question": "?"}), "Q2\n")

    def test_a_broken_file_is_refused(self):
        self.old_record()
        for text in ("[]", "{", '"x"'):
            self.file.write_text(text, encoding="utf-8")
            self.refused(args=["set", "run"], value={"summary": "x"})
            self.refused(args=["check"])
        for value in (5, "x", [5], [{"id": [], "reviews": 5}], None):
            self.old_record(lambda r, v=value: r.update(items=v, questions=v))
            self.refused(args=["check"])

    def test_no_folder_and_missing_parents(self):
        code, out = self.call("set", "run", value={"summary": "x"})
        self.assertEqual(code, 1)
        self.assertIn("Start with `init`", out)
        self.assertFalse(self.run_dir.exists())
        self.run_dir = self.run_dir / "a" / "b"
        self.file = self.run_dir / "state.json"
        self.start()

    def test_a_quoted_home_folder_is_expanded(self):
        home = str(self.input.parent)
        env = {"HOME": home, "USERPROFILE": home}
        value = {"repo": "~", "base": "main", "flow": FLOW, "scope": "x"}
        self.input.write_text(json.dumps(value), encoding="utf-8")
        with (
            mock.patch.dict(os.environ, env),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = state.main(["init", "~/my run", str(self.input)])
        self.assertEqual(code, 0)
        self.assertEqual(self.data()["repo"], Path(home).as_posix())
        self.assertTrue((Path(self.data()["skill"]) / "SKILL.md").is_file())

    def test_parallel_calls_lose_nothing(self):
        self.start()
        for n in range(5):
            calls = []
            for i in range(4):
                value = json.dumps({"commits": [{"sha": f"{n}-{i}", "subject": "x"}]})
                call = subprocess.Popen(
                    [
                        sys.executable,
                        state.__file__,
                        "append",
                        str(self.run_dir),
                        "export",
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                call.stdin.write(value.encode())
                call.stdin.close()
                calls.append(call)
            for call in calls:
                error = call.stderr.read()
                call.stdout.close()
                call.stderr.close()
                self.assertEqual((call.wait(), error), (0, b""))
        self.assertEqual(len({c["sha"] for c in self.item()["commits"]}), 20)

    def test_command_line(self):
        def script(*args, stdin=b""):
            return subprocess.run(
                [sys.executable, state.__file__, *args],
                check=False,
                input=stdin,
                capture_output=True,
            )

        self.start()
        got = script("set", str(self.run_dir), "run", stdin='{"summary": "é"}'.encode())
        self.assertEqual((got.returncode, got.stderr), (0, b""))
        self.assertIn("é", got.stdout.decode("utf-8"))
        for args in ((), ("set", "x"), ("check", "x", "y"), ("delete", "x")):
            got = script(*args)
            self.assertEqual(got.returncode, 2, args)
        self.assertIn("tier: empty | MUST | SHOULD", got.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
