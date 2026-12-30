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


TYPED, CALLED = typed("tol:review"), tool("Skill", skill="tol:test")
CASES = [
    ("no skill", [said("done")], "", []),
    ("a typed skill", [TYPED, said("done")], "", ["review"]),
    ("a called skill", [CALLED], "", ["test"]),
    ("two skills, one twice", [TYPED, CALLED, TYPED], "", ["review", "test"]),
    ("another plugin", [typed("other:review"), tool("Skill", skill="review")], "", []),
    ("only the lessons skill", [typed("tol:lessons")], "", []),
    ("closed in the last reply", [TYPED], "Done.\n\nLessons: none", []),
    ("closed in bold", [TYPED], "**Lessons:** none", []),
    ("only described", [TYPED], "Lessons: the skill assumes a main branch. Say the word.", ["review"]),
    ("recorded earlier", [TYPED], "Lessons: already recorded in #3", []),
    ("closed before", [TYPED, said("x\nLessons: none"), said("more")], "", []),
    ("closed by a draft", [TYPED, tool("Bash", command='python3 "a/file_lesson.py" draft x')], "", []),
    ("only a test of the script", [TYPED, tool("Bash", command="pytest test_file_lesson.py")], "", ["review"]),
    ("later stays open", [TYPED, said("Lessons: later")], "", ["review"]),
    ("a use after the answer", [TYPED, said("Lessons: none"), CALLED], "", ["test"]),
    ("asked a moment ago", [TYPED, asked(5), said("Lessons: later")], "", []),
    ("asked long ago", [TYPED, asked(45), said("Lessons: later")], "", ["review"]),
    ("a new use after an answer to the question", [TYPED, asked(5), said("Lessons: none"), CALLED], "", ["test"]),
    ("a quoted command", [entry("user", "why does <command-name>/tol:review</command-name> fail")], "", []),
    ("a summary", [entry("user", "<command-message>x</command-message><command-name>/tol:review", isCompactSummary=True)], "", []),
    ("a subagent", [entry("assistant", [{"type": "tool_use", "name": "Skill", "input": {"skill": "tol:test"}}], isSidechain=True)], "", []),
]  # fmt: skip


class RemindTest(unittest.TestCase):
    def test_who_is_asked(self):
        for name, lines, reply, expected in CASES:
            with self.subTest(name):
                self.assertEqual(expected, remind.to_ask(lines, reply, NOW))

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
        out = json.loads(self.run_hook([TYPED]).stdout)["hookSpecificOutput"]
        self.assertEqual("Stop", out["hookEventName"])
        self.assertIn("tol:review", out["additionalContext"])
        self.assertIn(remind.MARK, out["additionalContext"])

    def test_the_hook_is_silent(self):
        import os

        for name, more in {
            "already asked in this stop": {"stop_hook_active": True},
            "an agent still works": {"background_tasks": [{"type": "subagent"}]},
            "inside the daily run": {"env": os.environ | {"TOL_LESSONS_RUN": "1"}},
            "broken input": {"raw": "{oops"},
        }.items():
            with self.subTest(name):
                done = self.run_hook([TYPED], **more)
                self.assertEqual((0, ""), (done.returncode, done.stdout))

    def test_a_dev_server_does_not_silence_it(self):
        done = self.run_hook([TYPED], background_tasks=[{"type": "shell"}])
        self.assertIn("tol:review", done.stdout)
