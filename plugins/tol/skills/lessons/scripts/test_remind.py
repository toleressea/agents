import json
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import remind

NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)


def entry(kind, content, minutes_ago=60, **more):
    at = (NOW - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")
    return json.dumps(
        {"type": kind, "timestamp": at, "message": {"content": content}, **more}
    )


def typed(name):
    return entry(
        "user",
        f"<command-message>{name}</command-message>\n<command-name>/{name}</command-name>",
    )


def tool(name, **args):
    return entry("assistant", [{"type": "tool_use", "name": name, "input": args}])


def said(text):
    return entry("assistant", [{"type": "text", "text": text}])


def asked(minutes_ago):
    text = f"{remind.MARK}: this session used tol:review"
    return entry("attachment", "", minutes_ago, attachment={"content": [text]})


TYPED, CALLED, REPLY = (
    typed("tol:review"),
    tool("Skill", skill="tol:test"),
    said("Done."),
)
CASES = [
    ("no skill", [REPLY], []),
    ("a typed skill", [TYPED, REPLY], ["review"]),
    ("a called skill", [CALLED, REPLY], ["test"]),
    ("two skills, one twice", [TYPED, CALLED, TYPED, REPLY], ["review", "test"]),
    ("another plugin", [typed("other:review"), tool("Skill", skill="review"), REPLY], []),
    ("only the lessons skill", [typed("tol:lessons"), REPLY], []),
    ("typed just now, no reply yet", [TYPED], []),
    ("the old closing line has no meaning", [TYPED, said("Done.\n\nLessons: none")], ["review"]),
    ("the old closing line in bold", [TYPED, said("**Lessons:** none")], ["review"]),
    ("only described", [TYPED, said("Lessons: the skill assumes a main branch. Say the word.")], ["review"]),
    ("the old line for a recorded lesson", [TYPED, said("Lessons: already recorded in #3")], ["review"]),
    ("the old closing line, then more", [TYPED, said("x\nLessons: none"), said("more")], ["review"]),
    ("closed by a draft", [TYPED, tool("Bash", command='python3 "a/file_lesson.py" draft x'), REPLY], []),
    ("only a test of the script", [TYPED, tool("Bash", command="pytest test_file_lesson.py"), REPLY], ["review"]),
    ("the old later line", [TYPED, said("Lessons: later")], ["review"]),
    ("a use after a draft", [TYPED, tool("Bash", command="file_lesson.py draft x"), CALLED, REPLY], ["test"]),
    ("asked a moment ago", [TYPED, REPLY, asked(5), REPLY], []),
    ("asked long ago", [TYPED, REPLY, asked(45), REPLY], []),
    ("a new use after the reminder", [TYPED, REPLY, asked(5), CALLED, REPLY], ["test"]),
    ("a quoted command", [entry("user", "why does <command-name>/tol:review</command-name> fail"), REPLY], []),
    ("a summary", [entry("user", "<command-message>x</command-message><command-name>/tol:review", isCompactSummary=True), REPLY], []),
    ("a subagent", [entry("assistant", [{"type": "tool_use", "name": "Skill", "input": {"skill": "tol:test"}}], isSidechain=True), REPLY], []),
]  # fmt: skip


class RemindTest(unittest.TestCase):
    def test_who_is_asked(self):
        for name, lines, expected in CASES:
            with self.subTest(name):
                self.assertEqual(expected, remind.to_ask(lines))

    def run_hook(self, lines, env=None, **payload):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.jsonl"
            path.write_text("\n".join(lines), encoding="utf-8")
            data = {"transcript_path": str(path), **payload}
            return subprocess.run(
                [sys.executable, remind.__file__],
                input=json.dumps(data) if payload.get("raw") is None else payload["raw"],
                env=env, capture_output=True, text=True, check=False,
            )  # fmt: skip

    def test_the_hook_asks_with_the_name_and_its_mark(self):
        done = self.run_hook([TYPED, REPLY])
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual("UserPromptSubmit", out["hookEventName"])
        self.assertIn("tol:review", out["additionalContext"])
        self.assertIn(remind.MARK, out["additionalContext"])

    def test_the_hook_is_silent(self):
        import os

        for name, more in {
            "inside the daily run": {"env": os.environ | {"TOL_LESSONS_RUN": "1"}},
            "broken input": {"raw": "{oops"},
        }.items():
            with self.subTest(name):
                done = self.run_hook([TYPED, REPLY], **more)
                self.assertEqual((0, ""), (done.returncode, done.stdout))

    def test_a_running_agent_or_server_does_not_silence_it(self):
        # the reminder starts no turn, so it cannot end or disturb a wait
        for kind in ("subagent", "shell"):
            with self.subTest(kind):
                done = self.run_hook([TYPED, REPLY], background_tasks=[{"type": kind}])
                self.assertIn("tol:review", done.stdout)

    def test_it_never_starts_a_turn(self):
        hooks = Path(remind.__file__).parents[3] / "hooks" / "hooks.json"
        config = json.loads(hooks.read_text(encoding="utf-8"))["hooks"]
        self.assertNotIn("remind.py", json.dumps(config.get("Stop", [])))
        self.assertIn("remind.py", json.dumps(config["UserPromptSubmit"]))
