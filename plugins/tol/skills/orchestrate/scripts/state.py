"""Write and check the record of an orchestrate run, state.json.

usage: state.py <command> <run folder> [target] [file]

  init   <run> [file]           {"repo", "base", "flow", "scope"}: make the record
  set    <run> <target> [file]  replace fields, prints each old and new value
  append <run> <target> [file]  {"<list>": [entries]}: extend lists, prints the new ids
  ask    <run> [file]           {"question", "items", "options", "recommended"}: prints its id
  answer <run> <Q id> [file]    {"answer": "the user's words"}
  check  <run>                  list the problems, write nothing

The value is JSON from the file, or from stdin. A target is `run`, an item (`csv-export`), or
an entry with an id (`csv-export/AC1`, `csv-export/F3`). Leave out what you do not know yet.
Correct a wrong decision, review or test with a new entry that names it.

Exit codes: 0 done, 1 refused and nothing written, 2 wrong usage.
"""

import contextlib
import copy
import io
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

LEVELS = ("light", "standard", "deep")
NUMBER = "number"
QUESTION = "id of a question"
ANSWER = "id of an answered question"

# a tuple lists the allowed values, [x] is a list of x, any other string is text.
# this table drives the checks, the empty entries and the usage text
ITEM = {
    "id": "short name, chosen by you",
    "title": "text",
    "kind": ("change", "bug"),
    "level": LEVELS,
    "level_why": "text",
    "level_by": ANSWER + ", needed to lower the level",
    "phase": "a name in flow, or ready",
    "skipped": ["phase that was left out"],
    "now": "what an agent is doing, empty when none is",
    "agent": "id of that agent, its description while the id is unknown, or self",
    "blocked_on": "a block that is not a question",
    "summary": "what changed and why",
    "branch": "text",
    "design": "path",
    "approved_approach": ANSWER + ", for a deep item",
    "approved_result": ANSWER + ", for a deep item",
    "acceptance": [{"id": "given: AC1", "text": "text"}],
    "decisions": [
        {
            "what": "text",
            "choice": "text",
            "alternatives": ["text"],
            "why": "text",
            "by": ("user", "orchestrator"),
            "question": QUESTION,
        }
    ],
    "commits": [{"sha": "text", "subject": "text"}],
    "base_proof": {
        "result": ("", "fails", "none"),
        "command": "text",
        "exit": NUMBER + ", the exit code of the tests on the base commit",
        "line": "text, needed by fails",
        "reason": "text, needed by none",
    },
    "reviews": [
        {
            "round": NUMBER,
            "scope": ("item", "fix"),
            "result": ("done", "error"),
            "lenses": [
                {
                    "name": "text",
                    "result": ("findings", "none", "error"),
                    "files": ["path"],
                }
            ],
            "findings": [
                {
                    "id": "given: F1",
                    "source": "lens",
                    "file": "path",
                    "line": NUMBER,
                    "text": "text",
                    "cause": ("change", "fix"),
                    "action": ("open", "fixed", "skipped"),
                    "question": QUESTION,
                    "note": "text",
                }
            ],
            "note": "text",
        }
    ],
    "tests": [
        {
            "round": NUMBER,
            "result": ("pass", "fail", "not run"),
            "accepted": ANSWER + ", for a fail that the user accepts",
            "stages": [
                {
                    "name": "text",
                    "result": ("pass", "fail", "none-found"),
                    "command": "text",
                    "ran": NUMBER,
                    "line": "text",
                }
            ],
            "checks": [
                {
                    "ac": "acceptance id, or empty",
                    "title": "text",
                    "oracle": "text, needed by verified and failed",
                    "precondition": "text",
                    "status": ("verified", "failed", "not_verified"),
                    "evidence": "text, needed by verified and failed",
                    "reason": "text, needed by not_verified",
                    "tier": ("", "MUST", "SHOULD", "COULD", "WONT"),
                    "accepted": ANSWER + ", needed by WONT",
                }
            ],
        }
    ],
    "open": ["what is left"],
}
ASK = {
    "question": "text",
    "items": ["item id"],
    "options": [{"choice": "text", "shows": "what the user will see"}],
    "recommended": "one of the choices",
}
INIT = {
    "repo": "absolute path of the checkout",
    "base": "branch or commit",
    "flow": ["phase"],
    "scope": "the request, word for word",
}
RUN = {
    "run": "given",
    "session": "id of the Claude session",
    **INIT,
    "agreed": "the settled scope",
    "summary": "one line: where the run stands",
    "updated": "given",
    "questions": [
        {
            "id": "given: Q1",
            "at": "given",
            **ASK,
            "status": ("open", "answered"),
            "answer": "the user's words",
        }
    ],
    "items": [ITEM],
}
GIVEN = {"id", "run", "updated"}


class Refused(Exception):
    pass


def usage(spec=RUN, indent="  "):
    lines = []
    for key, kind in spec.items():
        many = "[]" if isinstance(kind, list) else ""
        kind = kind[0] if many else kind
        if isinstance(kind, dict):
            lines += [f"{indent}{key}{many}:", *usage(kind, indent + "  ")]
        else:
            lines.append(f"{indent}{key}{many}: {allowed(kind)}")
    return lines


def allowed(kind):
    return " | ".join(k or "empty" for k in kind) if isinstance(kind, tuple) else kind


def empty(kind):
    if isinstance(kind, dict):
        return {k: empty(v) for k, v in kind.items()}
    if isinstance(kind, list):
        return []
    return 0 if str(kind).startswith(NUMBER) else ""


def fill(kind, value):
    """Add the missing fields of a new entry. A wrong value stays, for shape() to report."""
    if isinstance(kind, list) and isinstance(value, list):
        return [fill(kind[0], v) for v in value]
    if isinstance(kind, dict) and isinstance(value, dict):
        known = {k: fill(v, value.get(k, empty(v))) for k, v in kind.items()}
        return known | {k: v for k, v in value.items() if k not in kind}
    return value


def dicts(value):
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def shape(kind, value, path, where, answers, found):
    """Report what does not fit the table. Returns a copy that fits, so the rules never crash."""

    def wrong(message):
        found.append((where, f"{path}: {message}"))
        return empty(kind)

    if isinstance(kind, dict):
        if not isinstance(value, dict):
            return wrong(f"needs an object with {', '.join(kind)}")
        dot = f"{path}." if path else ""
        for key in (k for k in value if k not in kind):
            found.append((where, f"{dot}{key}: unknown field"))
        for key in (k for k in kind if k not in value):
            found.append((where, f"{dot}{key}: missing"))
        return {
            k: shape(v, value[k], dot + k, where, answers, found)
            if k in value
            else empty(v)
            for k, v in kind.items()
        }
    if isinstance(kind, list):
        if not isinstance(value, list):
            return wrong("needs a list")
        out = []
        for v in value:
            name = (v.get("id") or v.get("title")) if isinstance(v, dict) else ""
            at = "/".join(str(x)[:40] for x in (where, name) if x)
            fits = shape(kind[0], v, path + "[]", at, answers, found)
            if isinstance(v, (dict, str)) and type(v) is type(fits):
                out.append(fits)
        return out
    if isinstance(kind, tuple):
        if value in kind:
            return value
        return wrong(
            f"{json.dumps(value)[:60]} is not allowed. Allowed: {allowed(kind)}"
        )
    if kind.startswith(NUMBER):
        return value if type(value) is int else wrong("needs a number")
    if not isinstance(value, str):
        return wrong("needs text")
    if value and kind.startswith(ANSWER) and answers.get(value) != "answered":
        return wrong(f"{value[:60]} is not an answered question")
    if value and kind == QUESTION and value not in answers:
        return wrong(f"{value[:60]} is not a question")
    return value


def problems(state):
    """Every (where, message) that is wrong in the record."""
    found = []
    questions = dicts(state.get("questions")) if isinstance(state, dict) else []
    answers = {str(q.get("id")): q.get("status") for q in questions}
    run = shape(RUN, state, "", "", answers, found)
    ids = [i["id"] for i in run["items"]]
    for name in ids:
        if name == "run" or not re.fullmatch(r"[\w.-]+", name):
            found.append((name, "id: use letters, digits, `-`, `_` and `.`, not `run`"))
    lists = [ids, [q["id"] for q in run["questions"]]]
    for q in run["questions"]:
        choices = [o["choice"] for o in q["options"]] or [""]
        if q["recommended"] not in choices:
            found.append((q["id"], "recommended: needs to be one of the choices"))
        if not q["question"].strip():
            found.append((q["id"], "question: is empty"))
        if q["status"] == "answered" and not q["answer"].strip():
            found.append((q["id"], "answer: is empty"))
        found += [(q["id"], f"items: no item {i}") for i in q["items"] if i not in ids]
    for item in run["items"]:
        lists += [[e["id"] for e in entries] for entries in numbered(item).values()]
        found += [
            (item["id"] + (f"/{at}" if at else ""), message)
            for at, message in item_problems(item, run)
        ]
    for names in lists:
        found += [
            (n, "id: is used twice") for n, c in Counter(names).items() if n and c > 1
        ]
    return found


def numbered(item):
    """The entries that get an id from this script."""
    reviews = dicts(item.get("reviews"))
    return {
        "AC": dicts(item.get("acceptance")),
        "F": [f for r in reviews for f in dicts(r.get("findings"))],
    }


def item_problems(item, run):
    deep = item["level"] == "deep"
    steps = [*run["flow"], "ready"]
    if item["phase"] not in steps:
        yield (
            "",
            f"phase: {item['phase']!r} is not allowed. Allowed: {' | '.join(steps)}",
        )
    elif (
        deep
        and not item["approved_approach"]
        and "implement" in steps[: steps.index(item["phase"]) + 1]
    ):
        message = "a deep item needs approved_approach before implement"
        yield "", f"phase: {message}. Go back to design"
    if item["level"] and not item["level_why"].strip():
        yield "", "level_why: is empty"
    if item["now"] and not item["agent"]:
        yield "", "agent: now needs the id of the agent, or self"
    for name in ("review", "test", *(["design"] if deep else [])):
        if name in item["skipped"]:
            yield "", f"skipped: {name} cannot be skipped at level {item['level']}"
    for result, field in (("fails", "line"), ("none", "reason")):
        if item["base_proof"]["result"] == result and not item["base_proof"][field]:
            yield "", f"base_proof: {result} needs {field}"
    for r in item["reviews"]:
        if r["result"] == "done" and any(x["result"] == "error" for x in r["lenses"]):
            yield f"review {r['round']}", "result: done with a lens in error"
    known = {a["id"] for a in item["acceptance"]}
    for c in (c for t in item["tests"] for c in t["checks"]):
        if c["ac"] and c["ac"] not in known:
            yield c["title"], f"ac: no acceptance check {c['ac']}"
        needs = ["title"]
        if c["status"] in ("verified", "failed"):
            needs += ["oracle", "evidence"]
        if c["status"] == "not_verified":
            needs += ["reason", "tier"]
        if c["tier"] == "WONT":
            needs += ["accepted"]
        for field in needs:
            if not c[field].strip():
                yield (
                    c["title"],
                    f"{field}: is empty, and {c['tier'] if field == 'accepted' else c['status']} needs it",
                )
    if item["phase"] == "ready":
        for at, message in unfinished(item, run, deep):
            yield at, f"ready: {message}"


def unfinished(item, run, deep):
    """What still stands between an item and `ready`."""
    # the last round with a check counts. One without an acceptance id is known by its title
    last = {}
    for t in item["tests"]:
        names = {c["ac"] or c["title"]: [] for c in t["checks"]}
        for c in t["checks"]:
            names[c["ac"] or c["title"]].append(c)
        last |= names
    if not item["acceptance"]:
        yield "", "no acceptance check"
    for a in item["acceptance"]:
        if a["id"] not in last:
            yield a["id"], "no check ran"
    for name, c in ((name, c) for name, checks in last.items() for c in checks):
        if c["status"] == "failed":
            yield name, "the last check failed"
        elif (
            c["status"] == "not_verified"
            and not c["accepted"]
            and (c["ac"] or c["tier"] == "MUST")
        ):
            yield name, "not verified, and the user did not accept it"
    test, review = (
        item[k][-1] if item[k] else {"result": ""} for k in ("tests", "reviews")
    )
    if test["result"] == "fail" and not test["accepted"]:
        yield "", "the last test round failed, and the user did not accept it"
    for f in numbered(item)["F"]:
        if f["action"] == "open":
            yield f["id"], "the finding is open"
    for q in run["questions"]:
        if q["status"] == "open" and item["id"] in q["items"]:
            yield q["id"], "the question is open"
    if item["blocked_on"]:
        yield "", "blocked_on is set"
    if "review" in run["flow"] and review["result"] != "done":
        yield "", "the last review is not done"
    if item["kind"] == "bug" and not item["base_proof"]["result"]:
        yield "", "a bug needs base_proof"
    for field in ("approved_approach", "approved_result") if deep else ():
        if not item[field]:
            yield "", f"a deep item needs {field}"


def find(state, target):
    """The entry a target names, and its part of the table."""
    if target == "run":
        return state, RUN
    name, _, entry = target.partition("/")
    items = {str(i.get("id")): i for i in dicts(state.get("items"))}
    if name not in items:
        raise Refused(f"no item {name}. Items: {', '.join(items) or 'none'}")
    if not entry:
        return items[name], ITEM
    parts = {
        "AC": ITEM["acceptance"][0],
        "F": ITEM["reviews"][0]["findings"][0],
    }
    for prefix, entries in numbered(items[name]).items():
        for e in entries:
            if e.get("id") == entry:
                return e, parts[prefix]
    raise Refused(f"no entry {entry} in {name}")


def only(patch, spec):
    """Refuse a value that is not an object with some of these fields."""
    if not isinstance(patch, dict) or not patch:
        raise Refused(f"needs a JSON object with one or more of: {', '.join(spec)}")
    for key in patch:
        if key not in spec:
            raise Refused(f"{key}: unknown field. Allowed: {', '.join(spec)}")


def set_fields(state, target, patch):
    entry, spec = find(state, target)
    only(patch, spec)
    for key in patch:
        if key in GIVEN & spec.keys():
            raise Refused(f"{key}: cannot be changed")
        if isinstance(spec[key], list) and isinstance(spec[key][0], dict):
            raise Refused(f"{key}: takes `{'ask' if key == 'questions' else 'append'}`")
    if spec is ITEM:
        if "now" in patch and "agent" not in patch:
            raise Refused("now: set agent in the same call")
        old, new = entry.get("level"), patch.get("level")
        if old in LEVELS and new in LEVELS and old != new:
            if "level_why" not in patch:
                raise Refused("level: set level_why in the same call")
            lower = LEVELS.index(new) < LEVELS.index(old)
            if lower and patch.get("level_by") in (None, "", entry.get("level_by")):
                raise Refused(
                    "level: only the user lowers it. Set level_by to the id of a new answer"
                )
    for key, value in patch.items():
        value = fill(spec[key], value)
        print(f"{key}: {show(entry.get(key))} -> {show(value)}")
        entry[key] = value


def append(state, target, patch):
    entry, spec = find(state, target)
    lists = {k: v for k, v in spec.items() if isinstance(v, list) and k != "questions"}
    if not lists:
        raise Refused(f"{target} has no lists. Use `set`")
    only(patch, lists)
    for key, value in patch.items():
        if not isinstance(value, list) or not isinstance(entry.get(key, []), list):
            raise Refused(f"{key}: needs a list")
    new = {k: fill(lists[k], v) for k, v in patch.items()}
    for old, added in [(entry, new)] + [({}, i) for i in dicts(new.get("items"))]:
        for prefix, entries in numbered(added).items():
            give_ids(prefix, numbered(old)[prefix], entries)
    for key, value in new.items():
        entry[key] = entry.get(key, []) + value
        print(f"{key}: {len(value)} added, {len(entry[key])} in total")
    if new.get("commits") and entry.get("approved_result"):
        entry["approved_result"] = ""
        print(
            "approved_result: cleared, the user has not seen these commits. Ask again"
        )
    if "reviews" in new:
        causes = [
            any(
                f.get("cause") == "fix" and f.get("action") != "skipped"
                for f in dicts(r.get("findings"))
            )
            for r in dicts(entry["reviews"])
        ]
        if sum(causes) > 1:
            print("STOP: two fix passes each added a problem")


def give_ids(prefix, old, new):
    used = [re.fullmatch(prefix + r"(\d+)", str(e.get("id"))) for e in old + new]
    n = max((int(m[1]) for m in used if m), default=0)
    for e in new:
        if not e["id"]:
            n += 1
            e["id"] = f"{prefix}{n}"
        print(f"{e['id']}: {show(e['text'])}")


def ask(state, patch):
    only(patch, ASK)
    entry = fill(RUN["questions"][0], patch) | {"at": now(), "status": "open"}
    questions = state.setdefault("questions", [])
    if not isinstance(questions, list):
        raise Refused("questions: is not a list in the file")
    # an old record has questions without an id, so count them too
    entry["id"] = f"Q{len(questions) + 1}"
    questions.append(entry)
    print(entry["id"])


def answer(state, name, patch):
    only(patch, {"answer": ""})
    for q in dicts(state.get("questions")):
        if q.get("id") == name:
            if q.get("status") != "open":
                raise Refused(f"{name} is already answered: {show(q.get('answer'))}")
            q |= {"status": "answered", "answer": patch["answer"]}
            print(f"{name} answered, for: {', '.join(q.get('items', [])) or 'the run'}")
            return
    raise Refused(f"no question {name}")


def show(value):
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 200 else text[:200] + "..."


def now():
    return datetime.now().astimezone().isoformat(timespec="minutes")


def parse(data, name):
    try:
        # Windows PowerShell adds a byte order mark in a pipe
        return json.loads(data.decode("utf-8-sig"))
    except ValueError as e:
        raise Refused(f"{name} is not JSON in UTF-8: {e}") from e


def save(path, state, before):
    state["updated"] = now()
    text = json.dumps(state, indent=1, ensure_ascii=False)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(text.encode("utf-8", "backslashreplace"))
        for _ in range(20):
            if (path.read_bytes() if path.exists() else None) != before:
                raise Refused(
                    "the record changed while this ran. Read it and try again"
                )
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # Windows, while another program reads the file
                time.sleep(0.1)
        raise Refused(f"{path.name} is held open by another program. Try again")
    finally:
        tmp.unlink(missing_ok=True)


def check(state):
    groups = {}
    for where, message in problems(state):
        groups.setdefault(message, []).append(where or "run")
    for message, places in groups.items():
        more = ", ..." if len(places) > 3 else ""
        print(f"{len(places)}x {message} ({', '.join(places[:3])}{more})")
    print(f"{len(groups)} kinds of problems" if groups else "ok")
    return 1 if groups else 0


def run(command, folder, target, source):
    path = Path(folder) / "state.json"
    before = path.read_bytes() if path.exists() else None
    if command == "init":
        if before is not None:
            raise Refused(f"{path} exists")
        old = None
    elif before is None:
        raise Refused(f"no {path}. Start with `init`")
    else:
        old = parse(before, path.name)
    if command == "check":
        return check(old)
    if old is not None and not isinstance(old, dict):
        raise Refused(f"{path.name} does not hold an object")
    data = Path(source).read_bytes() if source else sys.stdin.buffer.read()
    patch = parse(data, source or "stdin")
    said = io.StringIO()

    if command == "init":
        only(patch, INIT)
        for key in INIT:
            if not patch.get(key):
                raise Refused(f"{key}: is missing")
        if not Path(str(patch["repo"])).is_dir():
            raise Refused("repo: needs the path of the checkout, for a later session")
        state = fill(RUN, patch)
        state["run"] = path.absolute().parent.name
        state["session"] = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    else:
        state = copy.deepcopy(old)
        # printed after the write, so a refused call never shows a change
        with contextlib.redirect_stdout(said):
            if command == "ask":
                ask(state, patch)
            else:
                {"set": set_fields, "append": append, "answer": answer}[command](
                    state, target, patch
                )
    # an old record keeps the problems it had, so it can still be edited
    known = Counter(problems(old)) if old else Counter()
    new = Counter(problems(state)) - known
    if new:
        raise Refused("\n".join(f"{w or 'run'}: {m}" for w, m in new))
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, state, before)
    print((said.getvalue() or str(path)).rstrip())
    return 0


def main(argv):
    # how many arguments follow the run folder: the target, and whether a file may follow
    shapes = {"init": 0, "set": 1, "append": 1, "ask": 0, "answer": 1, "check": 0}
    command, *rest = argv or [""]
    targets = shapes.get(command, 0)
    most = 1 + targets + (command != "check")
    if command not in shapes or not 1 + targets <= len(rest) <= most:
        print(__doc__)
        print("Fields of a run:", *usage(), sep="\n")
        return 2
    folder, *rest = rest
    target = rest.pop(0) if targets else ""
    try:
        return run(command, folder, target, rest[0] if rest else None)
    except (Refused, OSError) as e:
        print(f"REFUSED, nothing written.\n{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
