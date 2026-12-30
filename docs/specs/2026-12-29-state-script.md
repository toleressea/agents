# state-script: one script writes and checks state.json

## Options

1. **Patches that name an entry by id (chosen).** Input is a JSON object. Lists only grow.
2. **Dotted paths with indexes** (`set items.0.reviews.1.action fixed`). Rejected: quoting breaks free text, and
   a wrong index overwrites an entry, which is the fault that started this item.
3. **The agent writes the whole file, and the script only checks it.** Rejected: old entries can still be lost.

## Commands: `skills/orchestrate/scripts/state.py`

`python3 state.py <command> <run folder> [target] [file]`. The value is JSON from `file`, or from stdin when
`file` is missing. Agents write a file, because Windows PowerShell 5.1 replaced `é` with `?` in a pipe
(tested). Read as `utf-8-sig`, because the same pipe adds a byte order mark.

| Command | Input | Effect |
|:---|:---|:---|
| `init <run>` | `repo`, `base`, `flow`, `scope` | Creates the file. `run` is the folder name, `session` comes from `CLAUDE_CODE_SESSION_ID`. Refuses when the file exists |
| `set <run> <target>` | fields to replace | Prints each old and new value |
| `append <run> <target>` | lists to extend | Adds entries, fills missing fields with empty values, gives ids |
| `ask <run>` | `question`, `items`, `options`, `recommended` | Adds a question and prints its id |
| `answer <run> <Q id>` | `{"answer": "the user's words"}` | Closes it. Refuses when it is already answered |
| `check <run>` | none | Lists problems. Never writes |

A target is `run`, an item id (`csv-export`), or an entry with an id (`csv-export/AC1`, `csv-export/F3`).
`set` replaces only plain fields, lists of plain text, and `base_proof`. Lists of objects take `append`. A wrong
decision or test entry is corrected by a new entry that names it.
No arguments prints the usage and the field table below, so `SKILL.md` drops its 30-line JSON block.

## Fields and values

**Run:** `run`, `session`, `repo`, `base`, `flow`, `scope`, `agreed`, `summary`, `updated`, `questions`, `items`.

**Question:** `id` (Q1), `at`, `question`, `items` (item ids), `options` (`{choice, shows}`: what the user will
see), `recommended` (one of the choices), `approves` (empty, `approach`, `result`, `level`), `status` (`open`, `answered`), `answer`.

**Item:** `id`, `title`, `phase` (a name in `flow`, or `ready`), `skipped`, `now`, `blocked_on`, `summary`, `branch`, `design`,
`commits` (`{sha, subject}`), `open`, and the fields below. `blocked_on` holds only a block that is not a question.
An item also waits when an open question lists it, so one answer frees every item.

| Needed by | Fields and values |
|:---|:---|
| gap-tiers | `acceptance`: `{id, text}` with AC1, AC2. Check: `ac` (an id or empty), `status` (`verified`, `failed`, `not_verified`), `reason`, `tier` (`MUST`, `SHOULD`, `COULD`, `WONT`), `accepted` (id of the answered question). `not_verified` needs `reason` and `tier`. `WONT` needs `accepted`. A `failed` check can also hold `accepted`, and keeps its status |
| oracles | Check: `title`, `was` (the old title of a renamed check), `oracle`, `precondition`, `evidence`. `verified` and `failed` need `oracle` and `evidence` |
| not-run | `tests`: `{round, result, commit, level, acceptance, accepted, stages, checks}`. The script fills `commit`, `level` and `acceptance` (the texts at that time). `result`: `pass`, `fail`, `not run`. Stage: `name`, `result` (`pass`, `fail`, `none-found`), `command`, `ran` (a number), `line`. `pass` needs a passed stage with `ran` above 0, and nothing failed |
| review-proof | `reviews`: `{round, scope, result, commit, level, lenses, findings, note}`. `scope`: `item` or `fix`. `result`: `done`, `error`. Lens: `name`, `result` (`findings`, `none`, `error`), `files`. `result = "done"` without lenses, or with a lens in `error`, is refused |
| limited-rounds | Finding: `id` (F1), `source`, `file`, `line`, `text`, `cause` (`change`, `fix`), `action` (`open`, `fixed`, `skipped`), `question`, `note`. When finished reviews of two commits each hold a finding with cause `fix` that is not `skipped`, and one is still `open`, `append` prints `STOP: two fix passes each added a problem` |
| fails-on-base | `kind` (`change`, `bug`), `base_proof`: `{result, command, exit, line, reason}`. `result`: `fails` (needs `command`, `line` and an `exit` other than 0) or `none` (needs `reason`) |
| quality-levels | `level` (`light`, `standard`, `deep`), `level_why`, `level_by`, `approved_approach`, `approved_result`. The last three hold ids of answered questions that approve this item. `stamp` (written by the script) counts the questions that existed at the last change |
| resume | `agent`: the id of the agent described in `now`, empty when none runs, `self` for the orchestrator's own work. `set` refuses `now` without `agent` |
| command-guard | none. Its switch is in the user's config |

**Decision:** `what`, `choice`, `alternatives`, `why`, `by` (`user`, `orchestrator`), `question`.

## Rules the script enforces

- Each review and test belongs to a commit (the last one, unless the entry names another) and to the item's level.
  `ready` counts only a last review and a last test round of the last commit, at this level or a higher one. A test round also needs the current acceptance checks.
- `ready` needs a check in the last test round for each acceptance id and for each check of an earlier round. Each is `verified`,
  or has `accepted`. A gap without `ac` blocks only as MUST. The round is `pass`, or has `accepted`. A `not run` never cancels a `fail`.
  When `flow` has `review`, the last review is `done`, and a full one (`scope = "item"`) exists at this level. No finding `open`.
  No open question or `blocked_on`. A `bug` item has `base_proof`. A `deep` item has both approvals. The error lists
  everything that is missing.
- A phase in `flow` is gone through or named in `skipped`.
- An approval needs a question with the right `approves`, for this item only, asked after the last change of what it approves:
  the design, the last result, or the level.
- An item with `implement` in `skipped` and no commits needs no review. Otherwise `skipped` cannot hold `review`, and it never holds `test`. It cannot hold `design` for a deep item.
- A deep item moves to `implement` only with `approved_approach`. A lower `level` needs a new `level_by` in the same call.
- A question that a field names must list this item. The script checks that it is answered. It cannot judge if the answer means yes.

## Writing

Compute the new state, list its problems, and subtract the problems the file already had (`Counter`). Refuse when any is left.
Messages name the field, the bad value and the allowed values. So an old record can still be edited, with no
second schema. Hold a system lock on `state.json.lock`, which ends with the process. Write a temporary file as UTF-8 in the same folder, then `os.replace`. Before the replace, read the file again and stop when
it changed. Try the replace a few times on `PermissionError`, because Windows refuses it while
`watch.py` has the file open. Exit codes: 0 done, 1 refused with nothing written, 2 wrong usage.

## The two old records

Both use another shape: text instead of `{id, text}` for acceptance, questions with `blocking` and no `id`, and in one of them `risk`,
`risk_why` and `gates`, or the status `pending`. `check` reports each kind once with a count, exits 1 and changes nothing.
That is the second half of the acceptance check. `watch.py` reads only `id` and `phase`, which stay.

## Files

`state.py`, `test_state.py`, `SKILL.md` (commands instead of the JSON block, and the `allowed-tools` entry), `docs/orchestrate.md`.

## Tests

Each command once, with the file on disk compared after a refusal. Unknown field and value. BOM and `é` in the input. Ids go on after a
reload. One answer frees two items. Each `ready` rule alone. The level and approval rules. A file changed between read and replace.
Small copies of both old shapes, written for the test, are reported and byte-identical after.

## Left out

Migration of old records, and a page for progress.

🤖 Generated with stochastic optimism by clankers 🤖
