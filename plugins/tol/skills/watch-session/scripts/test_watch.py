import json
import runpy
import sys
import time
from pathlib import Path

import pytest

WATCH = str(Path(__file__).with_name("watch.py"))


def entry(kind, content, **fields):
    return {"type": kind, "message": {"content": content}, **fields}


def text(value):
    return [{"type": "text", "text": value}]


def tool(name, **inp):
    return entry("assistant", [{"type": "tool_use", "name": name, "input": inp}])


def watch(entries, tmp_path, monkeypatch, capsys):
    """The lines that watch.py prints for entries written after it started."""
    transcript = tmp_path / "session.jsonl"
    transcript.write_text("", encoding="utf-8")
    waits = []

    def sleep(_):
        waits.append(1)
        if len(waits) > 1:
            raise SystemExit
        transcript.write_text(
            "".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8"
        )

    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(sys, "argv", [WATCH, str(transcript), str(tmp_path)])
    with pytest.raises(SystemExit):
        runpy.run_path(WATCH, run_name="__main__")
    return [line.strip() for line in capsys.readouterr().out.splitlines()]


def test_names_the_sender_of_each_user_entry(tmp_path, monkeypatch, capsys):
    entries = [
        entry("user", "typed"),
        entry("user", text("typed in a block")),
        entry("user", "hook message", isMeta=True),
        entry("user", text("skill text"), isMeta=True),
        entry("user", "summary with [Subagent hand-back]", isCompactSummary=True),
        entry("user", "Delegated task 1 is done"),
        entry("user", text("Delegated task 2 is done")),
        entry("user", "[Subagent hand-back] result", isMeta=True),
    ]
    assert watch(entries, tmp_path, monkeypatch, capsys) == [
        "OPERATOR: typed",
        "OPERATOR: typed in a block",
        "AGENT REPORT: Delegated task 1 is done",
        "AGENT REPORT: Delegated task 2 is done",
        "AGENT REPORT: [Subagent hand-back] result",
    ]


def test_reports_each_dispatch(tmp_path, monkeypatch, capsys):
    entries = [
        tool("Agent", description="fix the bug"),
        tool("AskUserQuestion", questions=[{"question": "Go on?"}]),
        tool("mcp__host__delegate_task", task="run the tests"),
        tool("Read", file_path="a.py"),
    ]
    assert watch(entries, tmp_path, monkeypatch, capsys) == [
        "Agent: fix the bug",
        "AskUserQuestion: Go on?",
        'mcp__host__delegate_task: {"task": "run the tests"}',
    ]
