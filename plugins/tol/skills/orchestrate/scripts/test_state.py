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
    "phase": "implement",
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
REVIEW = {"round": 1, "scope": "item", "result": "done"}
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
        self.assertEqual([p.name for p in self.run_dir.iterdir()], ["state.json"])
        return out

    def start(self, **item):
        self.ok(
            "init",
            value={
                "repo": str(self.input.parent),
                "base": "main",
                "flow": FLOW,
                "scope": "do it",
            },
        )
        self.ok("append", "run", value={"items": [ITEM | item]})

    def data(self):
        return json.loads(self.file.read_bytes())

    def item(self):
        return self.data()["items"][0]

    def answered(self, words="yes"):
        name = self.ok("ask", value={"question": "Go?", "items": ["export"]}).strip()
        self.ok("answer", name, value={"answer": words})
        return name

    def finish(self, checks=(CHECK,), **review):
        self.ok("append", "export", value={"reviews": [REVIEW | review]})
        self.ok(
            "append",
            "export",
            value={"tests": [{"round": 1, "result": "pass", "checks": list(checks)}]},
        )

    def ready(self, *missing):
        """Try to finish the item. `missing` is what the refusal must name."""
        args, value = ("set", "export"), {"phase": "ready"}
        if missing:
            return self.refused(*missing, args=args, value=value)
        return self.ok(*args, value=value)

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
        value = {"repo": ".", "base": "main", "flow": FLOW, "scope": "x"}
        self.refused("exists", args=["init"], value=value)

    def test_init_needs_every_field(self):
        code, out = self.call("init", value={"repo": "r"})
        self.assertEqual(code, 1)
        self.assertIn("base: is missing", out)
        value = {"repo": "my repo", "base": "main", "flow": FLOW, "scope": "x"}
        self.assertIn("path of the checkout", self.call("init", value=value)[1])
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
            ("set", "export", {"approved_result": "Q1"}, "not an answered question"),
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
        self.ready("AC1: ready: no check ran", "review", "base_proof", "blocked_on")

    def test_ready_uses_the_last_check(self):
        self.start()
        failed = CHECK | {"status": "failed"}
        self.finish(checks=[failed])
        self.ready("the last check failed")
        again = {"tests": [{"round": 2, "result": "pass", "checks": [CHECK]}]}
        self.ok("append", "export", value=again)
        self.ready()

    def test_a_later_check_of_the_same_round_hides_no_failure(self):
        self.start()
        self.finish(checks=[CHECK | {"status": "failed", "title": "menu"}, CHECK])
        self.ready("AC1: ready: the last check failed")

    def test_ready_with_gaps(self):
        self.start()
        self.finish(checks=[GAP | {"ac": "AC1", "tier": "COULD"}, GAP])
        self.ready("AC1: ready: not verified", "other caller: ready: not verified")
        name = self.answered()
        checks = [GAP | {"ac": "AC1", "accepted": name}, GAP | {"accepted": name}]
        test = {"round": 2, "result": "pass", "checks": checks}
        self.ok("append", "export", value={"tests": [test]})
        self.ready()

    def test_a_should_gap_does_not_block(self):
        self.start()
        self.finish(checks=[CHECK, GAP | {"tier": "SHOULD"}])
        self.ready()

    def test_ready_after_a_failed_round_needs_the_user(self):
        self.start()
        self.finish()
        failed = {"round": 2, "result": "fail"}
        self.ok("append", "export", value={"tests": [failed]})
        self.ready("the last test round failed")
        name = self.answered("that test was broken before")
        failed = {"round": 3, "result": "fail", "accepted": name}
        self.ok("append", "export", value={"tests": [failed]})
        self.ready()

    def test_ready_needs_closed_findings_and_a_done_review(self):
        self.start()
        self.finish(findings=[FINDING | {"action": "open"}])
        self.ready("F1: ready: the finding is open")
        self.ok("set", "export/F1", value={"action": "fixed"})
        error = REVIEW | {"round": 2, "result": "error"}
        self.ok("append", "export", value={"reviews": [error]})
        self.ready("the last review is not done")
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
        self.refused("lens in error", args=["append", "export"], value=value)
        for change, word in (
            ({"oracle": ""}, "oracle"),
            ({"evidence": ""}, "evidence"),
            ({"ac": "AC7"}, "no acceptance check AC7"),
            ({"status": "pending"}, "verified | failed | not_verified"),
            ({"status": "not_verified"}, "tier"),
            ({"status": "not_verified", "reason": "x", "tier": "WONT"}, "accepted"),
        ):
            with self.subTest(change=change):
                test = {"round": 1, "result": "pass", "checks": [CHECK | change]}
                self.refused(word, args=["append", "export"], value={"tests": [test]})

    def test_stop_after_two_fix_passes_with_a_new_problem(self):
        self.start()
        fix = REVIEW | {"scope": "fix", "findings": [FINDING | {"cause": "fix"}]}
        self.assertNotIn("STOP", self.ok("append", "export", value={"reviews": [fix]}))
        skipped = FINDING | {"cause": "fix", "action": "skipped"}
        value = {"reviews": [REVIEW | {"findings": [skipped]}]}
        self.assertNotIn("STOP", self.ok("append", "export", value=value))
        self.assertIn("STOP", self.ok("append", "export", value={"reviews": [fix]}))

    # levels

    def test_level_goes_up_freely_and_down_with_an_answer(self):
        self.start(level="light", phase="design")
        up = {"level": "deep"}
        self.refused("level_why", args=["set", "export"], value=up)
        self.ok("set", "export", value=up | {"level_why": "a migration"})
        down = {"level": "light", "level_why": "the user said so"}
        self.refused("only the user", args=["set", "export"], value=down)
        name = self.ok("ask", value={"question": "Lower?"}).strip()
        down["level_by"] = name
        self.refused("not an answered", args=["set", "export"], value=down)
        self.ok("answer", name, value={"answer": "yes, light"})
        self.ok("set", "export", value=down)
        self.ok("set", "export", value=up | {"level_why": "auth"})
        self.refused("only the user", args=["set", "export"], value=down)

    def test_deep_item_needs_both_approvals_and_a_design(self):
        self.start(phase="design", level="deep")
        value = {"skipped": ["design"]}
        self.refused("design cannot be skipped", args=["set", "export"], value=value)
        go = {"phase": "implement"}
        self.refused("approved_approach", args=["set", "export"], value=go)
        self.ok("set", "export", value=go | {"approved_approach": self.answered()})
        self.finish()
        self.ready("approved_result")
        self.ok("set", "export", value={"approved_result": self.answered()})
        out = self.ok("append", "export", value={"commits": [{"sha": "1"}]})
        self.assertIn("approved_result: cleared", out)
        self.ready("approved_result")

    def test_raised_during_implement_goes_back_to_design(self):
        self.start()
        up = {"level": "deep", "level_why": "a migration"}
        self.refused("Go back to design", args=["set", "export"], value=up)
        self.ok("set", "export", value=up | {"phase": "design"})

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
        self.assertIn("changed while", out)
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
