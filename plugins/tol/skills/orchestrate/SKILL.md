---
name: orchestrate
description: Take a request from idea to reviewed, tested commits. Splits it into items, rates the risk of each, asks the user only at the gates that risk calls for, then runs requirements, design, implement, review and test with agents, and keeps a permanent record of what was done, why, and who decided. Every phase is bound to a skill or to plain instructions, per user, per repo, or per run. Run only when the user invokes /orchestrate.
argument-hint: "[dry-run] [key=value ...] <what to build or fix>"
disable-model-invocation: true
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *)
---

# /tol:orchestrate

Arguments: $ARGUMENTS

## Config

!`python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" tol orchestrate "${CLAUDE_SKILL_DIR}" "${CLAUDE_PROJECT_DIR}"`

If the block above is missing (another agent, or the command did not run), read
`config.toml` next to this file, then `~/.agents/config/tol/orchestrate.toml` and
`.agents/config/tol/orchestrate.toml` in the repo, and merge them as the convention says.

You are the orchestrator. You read, decide, dispatch and record. Agents write the code, so
your context stays small enough to last the whole run, and nobody reviews their own work.

## 1. Start

1. Run folder: `~/.agents/orchestrate-runs/<yyyy-mm-dd>-<slug>/`. It stays out of the repo.
   Write `state.json` there (shape below) with the user's request word for word. This file
   is the permanent record of the run: what was done, why, and who decided.
2. `status`: how the user follows the run and answers you, from here to the end. When it is
   bound to a skill, give that skill the path of `state.json`.
3. Note the current branch and `git status`. Files that were already changed belong to the
   user: never stage, restore or edit them.

## 2. Requirements, for all items at once

Run the `requirements` phase, then rate each item with `risk` and give it the gates of that
level. Show the user one table: item, acceptance checks, risk and reason, gates. Then take
the open questions the way `status` says.

- If any item has a `requirements` gate, wait for the answer. Items without that gate and
  without an open question can start.
- The user may raise or lower a risk level. You may only raise it.
- Nobody there to answer (a headless run): save the state, end your turn with every open
  question and your suggestion for each, and continue when the session is resumed. Never answer a gate yourself.

## 3. Run each item

Set up `workspace`, then take the item through the rest of `order`.

| Phase | Who runs it |
|---|---|
| `design`, `implement`, any phase a config layer added | One fresh agent. It reads [brief.md](brief.md) first |
| `review`, `test` | You, when the slot is bound to a skill, because that skill starts its own agents. Otherwise one fresh agent that wrote none of the code |

- Give each agent only what it cannot find: the branch, the item, its acceptance checks, the
  settled decisions, the design path, and the slot's binding.
- **Gate:** after a gated phase, show its output the way `status` says, set `blocked_on` and wait. Keep other items
  moving. A yes covers only what you showed.
- **Findings:** check each one against the code before you act on it, since reviewers are
  wrong at times. Send accepted findings to an agent to fix, then run review and test again
  on what changed. After `rounds`, stop and list what is open.
- **A failed test is never closed by changing the check.** Fix the product, or ask the user.
- **`stops`** pause the item at any time.
- **A choice the scope did not settle:** take the smaller, reversible option and record it in
  `decisions` with `by: "orchestrator"`. Use `by: "user"` only for what the user really said.

An item is `ready` when every phase is done, no finding is open, and every acceptance check
is verified with evidence.

## 4. Finish

Leave the branch unmerged and unpushed. In a few lines, give the user: the branch, each item
with its result and its evidence, decisions you made for them, what is open, and what went
badly in the run that a config change would prevent.

## After an interruption

`state.json` is the record, not the conversation. Read it first, compare it with `git log`,
and check whether each agent marked in `now` still runs before you dispatch again.

## state.json

You are its only writer. Update it at every phase change, dispatch, result, question and
answer. Record the reason with each decision, so the file explains the run a year from now.

```json
{
  "run": "2026-01-31-csv-export",
  "session": "${CLAUDE_SESSION_ID}",
  "repo": "absolute path of the repo",
  "base": "main",
  "flow": ["requirements", "design", "implement", "review", "test"],
  "scope": "the user's request, word for word",
  "agreed": "the settled scope",
  "summary": "one line: where the run stands",
  "updated": "2026-01-31T14:02-05:00",
  "questions": [{"at": "", "question": "", "blocking": "<item id>", "status": "open|answered", "answer": ""}],
  "items": [{
    "id": "csv-export", "title": "Export the table as CSV",
    "risk": "low|medium|high", "risk_why": "", "gates": ["requirements"],
    "phase": "a phase in flow, or ready", "skipped": ["design"],
    "now": "what an agent is doing, empty when none is",
    "blocked_on": "what the user must answer, empty when nothing",
    "summary": "what changed and why", "branch": "orch/2026-01-31-csv-export", "design": "path",
    "acceptance": [""],
    "decisions": [{"what": "", "choice": "", "alternatives": [""], "why": "", "by": "user|orchestrator"}],
    "commits": [{"sha": "", "subject": ""}],
    "reviews": [{"round": 1, "note": "", "findings": [{"source": "", "file": "", "line": 0, "text": "", "action": "fixed|skipped|open", "note": ""}]}],
    "tests": [{"round": 1, "checks": [{"title": "", "status": "verified|failed|pending", "evidence": ""}]}],
    "open": [""]
  }]
}
```
