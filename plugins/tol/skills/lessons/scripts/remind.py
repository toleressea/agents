"""UserPromptSubmit hook: remind once of the lessons check of a tol skill that a session used.

A Stop hook would force an extra reply, which is noise for the user and replaces the report of a
delegated session. A lesson draft or the reminder itself closes the check. Any error lets the prompt through.
"""

import json
import os
import re
import sys

MARK = "tol lessons check"
USE = re.compile(
    r"^\s*<command-(?:message|name)>.*?<command-name>/?tol:([\w-]+)", re.DOTALL
)
DRAFT = re.compile(r"file_lesson\.py[\"']?\s+draft\b")


def events(entry):
    """What one transcript entry means: (kind, skill name) pairs."""
    message = entry.get("message") or {}
    content = message.get("content") or ""
    if entry.get("type") == "attachment" or entry.get("isMeta"):
        if MARK in json.dumps(entry):
            yield "closed", ""
    elif entry.get("type") == "user" and not entry.get("isCompactSummary"):
        blocks = content if isinstance(content, list) else [{"text": content}]
        for block in blocks:
            if found := USE.match(block.get("text") or ""):
                yield "used", found[1]
    elif entry.get("type") == "assistant" and isinstance(content, list):
        for block in content:
            if block.get("type") == "text":
                yield "replied", ""
            elif block.get("type") == "tool_use":
                call = block.get("input") or {}
                skill = str(call.get("skill") or "")
                if block.get("name") == "Skill" and skill.startswith("tol:"):
                    yield "used", skill[4:]
                elif DRAFT.search(str(call.get("command"))):
                    yield "closed", ""


def to_ask(lines):
    """The names of the skills to remind of: used, answered with a reply, and not closed."""
    used, ready = [], []
    for line in lines:
        # most of a long transcript is other work: parse only what can matter
        if not any(s in line for s in ("tol:", "file_lesson.py", MARK)) and (
            not used or '"assistant"' not in line
        ):
            continue
        entry = json.loads(line)
        if entry.get("isSidechain"):
            continue
        for kind, name in events(entry):
            if kind == "closed":
                used, ready = [], []
            elif kind == "replied":
                ready += [s for s in used if s not in ready]
                used = []
            elif name != "lessons" and name not in used:
                used.append(name)
    return ready


def main():
    payload = json.load(sys.stdin)
    if os.environ.get("TOL_LESSONS_RUN"):
        return
    with open(payload["transcript_path"], encoding="utf-8") as lines:
        skills = to_ask(lines)
    if skills:
        names = ", ".join(f"tol:{s}" for s in skills)
        text = (
            f"{MARK}: this session used {names}. A lesson is a wrong or missing instruction, a "
            "wasted step, a tool failure with a workaround, or a correction by the user. Record "
            "one with the tol:lessons skill, after the work the user asked for. Without one, "
            "do not mention lessons or this reminder in the reply."
        )
        out = {"hookEventName": "UserPromptSubmit", "additionalContext": text}
        print(json.dumps({"hookSpecificOutput": out}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"lessons reminder skipped: {type(e).__name__}: {e}", file=sys.stderr)
