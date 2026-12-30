"""Stop hook: ask once for the lessons check of a tol skill that a session used.

A check is closed by a lesson draft, or by a reply line `Lessons: none` or `Lessons: already ...`.
A line that only describes a lesson does not count. Any error here lets the turn end.
"""

import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta

AGAIN = timedelta(minutes=30)
MARK = "tol lessons check"
USE = re.compile(
    r"^\s*<command-(?:message|name)>.*?<command-name>/?tol:([\w-]+)", re.DOTALL
)
ANSWER = re.compile(r"^\W*Lessons?:\W*(?:none|already)\b", re.MULTILINE | re.IGNORECASE)
DRAFT = re.compile(r"file_lesson\.py[\"']?\s+draft\b")
WORKERS = {"subagent", "workflow", "teammate"}


def closes(text):
    return bool(ANSWER.search(text))


def events(entry):
    """What one transcript entry means: (kind, skill name) pairs."""
    message = entry.get("message") or {}
    content = message.get("content") or ""
    if entry.get("type") == "attachment" or entry.get("isMeta"):
        if MARK in json.dumps(entry):
            yield "asked", ""
    elif entry.get("type") == "user" and not entry.get("isCompactSummary"):
        blocks = content if isinstance(content, list) else [{"text": content}]
        for block in blocks:
            if found := USE.match(block.get("text") or ""):
                yield "used", found[1]
    elif entry.get("type") == "assistant" and isinstance(content, list):
        for block in content:
            if block.get("type") == "text" and closes(block["text"]):
                yield "closed", ""
            elif block.get("type") == "tool_use":
                call = block.get("input") or {}
                skill = str(call.get("skill") or "")
                if block.get("name") == "Skill" and skill.startswith("tol:"):
                    yield "used", skill[4:]
                elif DRAFT.search(str(call.get("command"))):
                    yield "closed", ""


def to_ask(lines, last_reply, now):
    """The names of the skills with an open check. Empty when it is not time to ask."""
    skills, asked = [], None
    for line in lines:
        # most of a long transcript is other work: parse only what can matter
        if not any(s in line for s in ("tol:", "Lessons:", "file_lesson.py", MARK)):
            continue
        entry = json.loads(line)
        if entry.get("isSidechain"):
            continue
        for kind, name in events(entry):
            if kind == "closed":
                skills, asked = [], None
            elif kind == "asked":
                asked = datetime.fromisoformat(entry["timestamp"])
            elif name != "lessons" and name not in skills:
                skills.append(name)
    if closes(last_reply) or (asked and now - asked < AGAIN):
        return []
    return skills


def main():
    payload = json.load(sys.stdin)
    if os.environ.get("TOL_LESSONS_RUN") or payload.get("stop_hook_active"):
        return
    # the turn goes on when these finish
    if any(t.get("type") in WORKERS for t in payload.get("background_tasks") or []):
        return
    with open(payload["transcript_path"], encoding="utf-8") as lines:
        skills = to_ask(
            lines,
            payload.get("last_assistant_message") or "",
            datetime.now(UTC),
        )
    if skills:
        names = ", ".join(f"tol:{s}" for s in skills)
        text = (
            f"{MARK}: this session used {names}, and the Lessons step at the end of each is "
            "still open. A lesson is a wrong or missing instruction, a wasted step, a tool "
            "failure with a workaround, or a correction by the user. With a lesson, the step "
            "goes through the tol:lessons skill. Without one, the reply is only the line "
            "`Lessons: none`, or `Lessons: already recorded in #<issue>`. While the work of the skill goes on, it is only the line "
            "`Lessons: later`. The user has already seen the last reply, so it is not repeated."
        )
        out = {"hookEventName": "Stop", "additionalContext": text}
        print(json.dumps({"hookSpecificOutput": out}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"lessons reminder skipped: {type(e).__name__}: {e}", file=sys.stderr)
