"""Write and check the record of an orchestrate run, state.json.

usage: state.py <command> <run folder> [target] [file]

  init   <run> [file]           {"repo", "base", "flow", "scope"}: make the record
  set    <run> <target> [file]  replace fields, prints each old and new value
  append <run> <target> [file]  {"<list>": [entries]}: extend lists, prints the new ids
  ask    <run> [file]           {"question", "items", "options", "recommended", "approves"}:
                                prints its id
  answer <run> <Q id> [file]    {"answer": "the user's words"}
  check  <run>                  list the problems, write nothing

The value is JSON from the file, or from stdin. A target is `run`, an item (`csv-export`), or
an entry with an id (`csv-export/AC1`, `csv-export/F3`). Leave out what you do not know yet.
Correct a wrong decision, review or test with a new entry that names it.
Record in the order things happen: a review or test counts only for the commit and level it
was made for, and an approval only when its question was asked after the last change.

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

if os.name == "nt":
    import msvcrt
else:
    import fcntl

LEVELS = ("light", "standard", "deep")
NUMBER = "number"
QUESTION = "id of a question"
ANSWER = "id of an answered question"
COMMIT = "sha it was made for, the last commit when left out"

# a tuple lists the allowed values, [x] is a list of x, any other string is text.
# this table drives the checks, the empty entries and the usage text
ITEM = {
    "id": "short name, chosen by you",
    "title": "text",
    "kind": ("change", "bug"),
    "level": LEVELS,
    "level_why": "text",
    "level_by": ANSWER + " that approves level, needed to lower it",
    "phase": "a name in flow, or ready",
    "skipped": ["phase that was left out"],
    "now": "what an agent is doing, empty when none is",
    "agent": "id of that agent, its description while the id is unknown, or self",
    "blocked_on": "a block that is not a question",
    "summary": "what changed and why",
    "branch": "text",
    "design": "path",
    "approved_approach": ANSWER + " that approves approach, for a deep item",
    "approved_result": ANSWER + " that approves result, for a deep item",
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
        "command": "text, needed by fails",
        "exit": NUMBER + ", the exit code of the tests on the base commit, not 0",
        "line": "text, needed by fails",
        "reason": "text, needed by none",
    },
    "reviews": [
        {
            "round": NUMBER,
            "scope": ("item", "fix"),
            "result": ("done", "error"),
            "commit": COMMIT,
            "level": "given",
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
            "commit": COMMIT,
            "level": "given",
            "acceptance": ["given: the checks as they were"],
            "accepted": ANSWER + ", when the user accepts a fail or not run",
            "stages": [
                {
                    "name": "text",
                    "result": ("pass", "fail", "none-found"),
                    "command": "text",
                    "ran": NUMBER + " of tests that ran",
                    "line": "text",
                }
            ],
            "checks": [
                {
                    "ac": "acceptance id, or empty",
                    "title": "text",
                    "was": "the old title of a renamed check",
                    "oracle": "text, needed by verified and failed",
                    "precondition": "text",
                    "status": ("verified", "failed", "not_verified"),
                    "evidence": "text, needed by verified and failed",
                    "reason": "text, needed by not_verified",
                    "tier": ("", "MUST", "SHOULD", "COULD", "WONT"),
                    "accepted": ANSWER + ", when the user accepts it. Needed by WONT",
                }
            ],
        }
    ],
    "open": ["what is left"],
    # how many questions existed at the last change. Only a later one can approve it
    "stamp": {k: NUMBER + ", given" for k in ("approach", "result", "level")},
}
ASK = {
    "question": "text",
    "items": ["item id"],
    "options": [{"choice": "text", "shows": "what the user will see"}],
    "recommended": "one of the choices",
    "approves": ("", "approach", "result", "level"),
}
INIT = {
    "repo": "absolute path of the checkout",
    "base": "branch or commit",
    "flow": ["phase"],
    "scope": "the request, word for word, with its key=value settings",
}
RUN = {
    "run": "given",
    "session": "id of the Claude session",
    "skill": "given: the folder with SKILL.md, to read again when its text is gone",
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
GIVEN = {"id", "run", "skill", "stamp", "updated"}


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
    return 0 if isinstance(kind, str) and kind.startswith(NUMBER) else ""


def fill(kind, value):
    """Add the missing fields of a new entry. A wrong value stays, for shape() to report."""
    if isinstance(kind, list) and isinstance(value, list):
        return [fill(kind[0], v) for v in value]
    if isinstance(kind, dict) and isinstance(value, dict):
        known = {k: fill(v, value.get(k, empty(v))) for k, v in kind.items()}
        return known | {k: v for k, v in value.items() if k not in kind}
    return value


def plain(value):
    return value if isinstance(value, list) else []


def dicts(value):
    return [v for v in plain(value) if isinstance(v, dict)]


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
        out, every = [], answers
        for v in value:
            name = (v.get("id") or v.get("title")) if isinstance(v, dict) else ""
            if kind[0] is ITEM:
                answers = {k: q for k, q in every.items() if name in plain(q["items"])}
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
    status = answers.get(value, {}).get("status")
    if value and kind.startswith(ANSWER) and status != "answered":
        return wrong(f"{value[:60]} is not an answered question about this item")
    if value and kind == QUESTION and value not in answers:
        return wrong(f"{value[:60]} is not a question about this item")
    return value


def problems(state):
    """Every (where, message) that is wrong in the record."""
    found = []
    questions = dicts(state.get("questions")) if isinstance(state, dict) else []
    answers = {str(q.get("id")): {"items": []} | q for q in questions}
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
        if q["approves"] and len(q["items"]) != 1:
            found.append((q["id"], "approves: needs exactly one item in items"))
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


def rank(level):
    return LEVELS.index(level) if level in LEVELS else -1


def approves(run, item, field, kind):
    """One question serves one approval of one item, and only what existed when it was asked."""
    for n, q in enumerate(dicts(run.get("questions")), 1):
        if q.get("id") == item.get(field):
            return (
                (q.get("status"), q.get("approves")) == ("answered", kind)
                and q.get("items") == [item["id"]]
                and n > item["stamp"][kind]
            )
    return False


def changed(item):
    """False for an item without code, which has nothing to review."""
    return bool(item["commits"]) or "implement" not in item["skipped"]


def item_problems(item, run):
    deep = item["level"] == "deep"
    steps = [*run["flow"], "ready"]
    if item["phase"] not in steps:
        message = f"{item['phase']!r} is not allowed. Allowed: {' | '.join(steps)}"
        yield "", f"phase: {message}"
    elif (
        deep
        and "implement" in steps[: steps.index(item["phase"]) + 1]
        and not (
            item["design"] and approves(run, item, "approved_approach", "approach")
        )
    ):
        message = "a deep item needs design, and approved_approach for it, before"
        yield "", f"phase: {message} implement. Go back to design"
    if item["level"] and not item["level_why"].strip():
        yield "", "level_why: is empty"
    if item["now"] and not item["agent"]:
        yield "", "agent: now needs the id of the agent, or self"
    for name in ["test"] + ["review"] * changed(item) + ["design"] * deep:
        if name in item["skipped"]:
            yield "", f"skipped: {name} cannot be skipped at level {item['level']}"
    proof = item["base_proof"]
    needs = {"fails": ("command", "exit", "line"), "none": ("reason",)}
    for field in needs.get(proof["result"], ()):
        if not proof[field]:
            yield "", f"base_proof: {proof['result']} needs {field}"
    if not all(c["sha"].strip() for c in item["commits"]):
        yield "", "commits[].sha: is empty"
    shas = {c["sha"] for c in item["commits"]} | {""}
    for kind in ("reviews", "tests"):
        for e in item[kind]:
            if e["commit"] not in shas:
                yield f"{kind} {e['round']}", f"commit: {e['commit']} is not in commits"
    for r in item["reviews"]:
        results = [x["result"] for x in r["lenses"]]
        if r["result"] == "done" and (not results or "error" in results):
            message = "done needs the lenses that ran, with none in error"
            yield f"reviews {r['round']}", f"result: {message}"
    for t in item["tests"]:
        ran = any(x["result"] == "pass" and x["ran"] > 0 for x in t["stages"])
        failed = any(x["result"] == "fail" for x in t["stages"])
        failed = failed or any(c["status"] == "failed" for c in t["checks"])
        if t["result"] == "pass" and (failed or not ran):
            message = "pass needs a passed stage with ran above 0, and nothing failed"
            yield f"tests {t['round']}", f"result: {message}"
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
                by = c["tier"] if field == "accepted" else c["status"]
                yield c["title"], f"{field}: is empty, and {by} needs it"
    if item["phase"] == "ready":
        for at, message in unfinished(item, run, deep):
            yield at, f"ready: {message}"


def unfinished(item, run, deep):
    """What still stands between an item and `ready`."""
    sha = item["commits"][-1]["sha"] if item["commits"] else ""

    def current(entry):
        return entry["commit"] == sha and rank(entry["level"]) >= rank(item["level"])

    tests = item["tests"]
    asked = [a["text"] for a in item["acceptance"]]
    checks = tests[-1]["checks"] if tests else []
    if not item["acceptance"]:
        yield "", "no acceptance check"
    for a in item["acceptance"]:
        if a["id"] not in [c["ac"] for c in checks]:
            yield a["id"], "no check in the last test round"
    known = {}
    for c in (c for t in tests for c in t["checks"]):
        known.pop((c["ac"], c["was"]), None)
        known[c["ac"], c["title"]] = 0
    message = "a check of an earlier test round is missing. Renamed: name the old title"
    message += " in `was`. Obsolete: keep it as a gap that the user accepts"
    for ac, title in known:
        if (ac, title) not in [(c["ac"], c["title"]) for c in checks]:
            yield title, message
    for c in checks:
        gap = c["status"] == "not_verified" and (c["ac"] or c["tier"] == "MUST")
        if (gap or c["status"] == "failed") and not c["accepted"]:
            yield (
                c["ac"] or c["title"],
                f"{c['status']}, and the user did not accept it",
            )
    if tests and not (current(tests[-1]) and tests[-1]["acceptance"] == asked):
        yield "", "the last test round is older than the last commit, level or check"
    if tests and tests[-1]["result"] != "pass" and not tests[-1]["accepted"]:
        yield "", f"the last test round is `{tests[-1]['result']}`, and not accepted"
    ran = [t for t in tests if t["result"] != "not run"]
    if ran and ran[-1]["result"] == "fail" and not ran[-1]["accepted"]:
        yield "", "a failed test round needs a pass, or a fail that the user accepts"
    if "review" in run["flow"] and changed(item):
        reviews = item["reviews"]
        if not reviews or reviews[-1]["result"] != "done" or not current(reviews[-1]):
            yield "", "no finished review of the last commit at this level"
        if not any(
            (r["scope"], r["result"]) == ("item", "done")
            and rank(r["level"]) >= rank(item["level"])
            for r in reviews
        ):
            yield "", "no finished review of the whole item at this level"
    for f in numbered(item)["F"]:
        if f["action"] == "open":
            yield f["id"], "the finding is open"
    for q in run["questions"]:
        if q["status"] == "open" and item["id"] in q["items"]:
            yield q["id"], "the question is open"
    if item["blocked_on"]:
        yield "", "blocked_on is set"
    if item["kind"] == "bug" and not item["base_proof"]["result"]:
        yield "", "a bug needs base_proof"
    if deep and not approves(run, item, "approved_result", "result"):
        yield "", "a deep item needs approved_result, asked after the last result"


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


def stamp(state, item, *kinds):
    marks = item.get("stamp")
    if not isinstance(marks, dict):
        marks = empty(ITEM["stamp"])
    item["stamp"] = marks | dict.fromkeys(kinds, len(dicts(state.get("questions"))))


def set_fields(state, target, patch):
    entry, spec = find(state, target)
    only(patch, spec)
    for key in patch:
        if key in GIVEN & spec.keys():
            raise Refused(f"{key}: cannot be changed")
        if isinstance(spec[key], list) and isinstance(spec[key][0], dict):
            raise Refused(f"{key}: takes `{'ask' if key == 'questions' else 'append'}`")
    before = dict(entry)
    for key, value in patch.items():
        value = fill(spec[key], value)
        print(f"{key}: {show(entry.get(key))} -> {show(value)}")
        entry[key] = value
    if spec is ITEM["acceptance"][0]:
        stamp(state, find(state, target.partition("/")[0])[0], "result")
    if spec is not ITEM:
        return
    stamp(state, entry)
    if "now" in patch and "agent" not in patch:
        raise Refused("now: set agent in the same call")
    old, new = before.get("level"), entry.get("level")
    lower = rank(new) < rank(old) and new in LEVELS
    needs = {"level_by": "level"} if lower or patch.get("level_by") else {}
    if old in LEVELS and old != new and "level_why" not in patch:
        raise Refused("level: set level_why in the same call")
    if patch.get("design"):
        stamp(state, entry, "approach")
    for kind in ("approach", "result"):
        if patch.get(f"approved_{kind}"):
            needs[f"approved_{kind}"] = kind
    for field, kind in needs.items():
        if not approves(state, entry, field, kind):
            raise Refused(
                f"{field}: needs an answered question with approves={kind} and "
                f'items=["{entry["id"]}"], asked after the last {kind} was recorded'
            )
    if "level" in patch:
        stamp(state, entry, "level")
    if "phase" in patch:
        in_order(state, entry, before.get("phase"))


def in_order(state, item, start):
    """Refuse a step over a phase that is not in `skipped`."""
    steps = [*plain(state.get("flow")), "ready"]
    if start not in steps or item.get("phase") not in steps:
        return
    between = steps[steps.index(start) + 1 : steps.index(item["phase"])]
    missing = [p for p in between if p not in plain(item.get("skipped"))]
    if missing:
        raise Refused(
            f"phase: {', '.join(missing)} comes before {item['phase']}. "
            "Go through it, or add it to skipped"
        )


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
    items = dicts(new.get("items"))
    for old, added in [(entry, new)] + [({}, i) for i in items]:
        for prefix, entries in numbered(added).items():
            give_ids(prefix, numbered(old)[prefix], entries)
    for key, value in new.items():
        entry[key] = entry.get(key, []) + value
        print(f"{key}: {len(value)} added, {len(entry[key])} in total")
    for item in items:
        stamp(state, item, *ITEM["stamp"])
        mark_results(item, item)
        in_order(state, item, (plain(state.get("flow")) or [""])[0])
    if spec is ITEM:
        if new.keys() & {"acceptance", "commits", "reviews", "tests"}:
            stamp(state, entry, "result")
        mark_results(entry, new)
    if "reviews" in new and fix_cycle(entry):
        print("STOP: two fix passes each added a problem")


def mark_results(item, new):
    """Tie each new review and test to what it was made for."""
    commits = dicts(item.get("commits"))
    for e in dicts(new.get("reviews")) + dicts(new.get("tests")):
        e["commit"] = e["commit"] or (commits[-1].get("sha") if commits else "")
        e["level"] = item.get("level", "")
    for t in dicts(new.get("tests")):
        t["acceptance"] = [a.get("text") for a in dicts(item.get("acceptance"))]


def fix_cycle(item):
    """A rerun looks at the same commit, so it is not another pass."""
    passes, left = set(), False
    for r in dicts(item["reviews"]):
        actions = [
            f.get("action")
            for f in dicts(r.get("findings"))
            if f.get("cause") == "fix" and f.get("action") != "skipped"
        ]
        left = left or "open" in actions
        if actions and r.get("result") == "done":
            passes.add(str(r.get("commit")))
    return left and len(passes) > 1


def give_ids(prefix, old, new):
    used = [re.fullmatch(prefix + r"(\d+)", str(e.get("id"))) for e in old + new]
    n = max((int(m[1]) for m in used if m), default=0)
    for e in new:
        if not e["id"]:
            n += 1
            e["id"] = f"{prefix}{n}"
        print(f"{e['id']}: {show(e['text'])}")


def ask(state, _, patch):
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
        value = json.loads(data.decode("utf-8-sig"))
        # half of a surrogate pair passes as JSON, and no file can hold it
        json.dumps(value, ensure_ascii=False).encode()
        return value
    except ValueError as e:
        raise Refused(f"{name} is not JSON in UTF-8: {e}") from e


@contextlib.contextmanager
def locked(path):
    """One writer at a time. The system drops the lock of a dead process, so none is stale."""
    with open(path.with_name(path.name + ".lock"), "ab") as f:
        for _ in range(400):
            try:
                if os.name == "nt":
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise Refused("another call holds the record. Try again")
        try:
            yield
        finally:
            if os.name == "nt":
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def read(path):
    """The bytes, or None without a file. Windows refuses a read during a replace."""
    for _ in range(20):
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return None
        except PermissionError:
            time.sleep(0.05)
    raise Refused(f"{path.name} is held open by another program. Try again")


def save(path, state, before):
    state["updated"] = now()
    text = json.dumps(state, indent=1, ensure_ascii=False)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(text.encode())
        for _ in range(20):
            if read(path) != before:
                raise Refused("another program changed the record. Read it, try again")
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
    lines = []
    for message, places in groups.items():
        more = ", ..." if len(places) > 3 else ""
        lines.append(f"{len(places)}x {message} ({', '.join(places[:3])}{more})")
    lines.append(f"{len(groups)} kinds of problems" if groups else "ok")
    return (1 if groups else 0), "\n".join(lines)


def start(patch, path):
    only(patch, INIT)
    for key in INIT:
        if not patch.get(key):
            raise Refused(f"{key}: is missing")
    repo = Path(str(patch["repo"])).expanduser()
    if not repo.is_absolute() or not repo.is_dir():
        raise Refused(
            "repo: needs the absolute path of a folder. On Windows write D:/x, not /d/x"
        )
    state = fill(RUN, patch)
    state["repo"] = repo.as_posix()
    state["run"] = path.absolute().parent.name
    state["session"] = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    state["skill"] = Path(__file__).resolve().parents[1].as_posix()
    return state


def change(command, state, target, patch):
    """Change the state in place. Returns what to print."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        calls = {"set": set_fields, "append": append, "ask": ask, "answer": answer}
        calls[command](state, target, patch)
    return said.getvalue().rstrip()


def refuse_new(command, old, state):
    """An old record keeps the problems it had, so it can still be edited."""
    new = Counter(problems(state)) - (Counter(problems(old)) if old else Counter())
    if not new:
        return
    lines = [f"{where or 'run'}: {message}" for where, message in new]
    if command != "set" and any(m.startswith("ready:") for _, m in new):
        lines.append("A ready item takes no new work: set its phase back first")
    raise Refused("\n".join(lines))


def run(command, folder, target, source):
    """Exit code and what to print."""
    path = Path(folder).expanduser() / "state.json"
    if command != "init" and not path.exists():
        raise Refused(f"no {path}. Start with `init`")
    if command == "check":
        return check(parse(read(path), path.name))
    data = Path(source).read_bytes() if source else sys.stdin.buffer.read()
    patch = parse(data, source or "stdin")
    if command == "init":
        state, said = start(patch, path), str(path)
        refuse_new(command, None, state)
        path.parent.mkdir(parents=True, exist_ok=True)
    with locked(path):
        before = read(path)
        if command != "init":
            old = parse(before, path.name)
            if not isinstance(old, dict):
                raise Refused(f"{path.name} does not hold an object")
            state = copy.deepcopy(old)
            said = change(command, state, target, patch)
            refuse_new(command, old, state)
        elif before is not None:
            raise Refused(f"{path} exists")
        save(path, state, before)
    return 0, said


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
        code, said = run(command, folder, target, rest[0] if rest else None)
    except (Refused, OSError) as e:
        print(f"REFUSED, nothing written.\n{e}", file=sys.stderr)
        return 1
    # outside the try: a failed print is not a refused write
    print(said)
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
