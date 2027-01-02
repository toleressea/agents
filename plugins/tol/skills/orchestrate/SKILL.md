---
name: orchestrate
description: Take a request from idea to reviewed, tested commits. Settles the scope with the user once, then runs design, implement, review and test with agents, and keeps a permanent record of what was done, why, and who decided. Every phase is bound to a skill or to plain instructions, per user, per repo, or per run. Run only when the user invokes /orchestrate.
argument-hint: "[dry-run] [key=value ...] <what to build or fix>"
disable-model-invocation: true
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *), Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/state.py" *)
---

# /tol:orchestrate

Arguments: $ARGUMENTS

## Config

!`python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" tol orchestrate "${CLAUDE_SKILL_DIR}" "${CLAUDE_PROJECT_DIR}"`

If the block above is missing (another agent, or the command did not run), read
`config.toml` next to this file, then `~/.agents/config/tol/orchestrate.toml` and
`.agents/config/tol/orchestrate.toml` in the repo, and merge them as the convention says.

You are the orchestrator. You decide, dispatch and record, keep independent items running at the
same time, and pass findings between the agents. Agents write the code, so your context stays
small enough to last the whole run, and nobody reviews their own work.

## 1. Start

1. Run folder: `~/.agents/orchestrate-runs/<yyyy-mm-dd>-<slug>/`. It stays out of the repo.
   `init` the record there (see "The record") with the user's request word for word.
2. `status`: how the user follows the run and answers you, from here to the end. When it is
   bound to a skill, give that skill the path of `state.json`.
3. Note the current branch and `git status`. Files that were already changed belong to the
   user: never stage, restore or edit them.

## 2. Requirements, for all items at once

Run the `requirements` phase with the user, following `status`. Settle everything you can
here, because this is the phase where they are present. With several independent items, let
parallel agents read the code and reproduce the bugs. They change nothing in the checkout.
`append` each item with its acceptance checks, one observable result per check. Then show the
items and the groups that `workspace` gives, with what stays serial and why, and any shared
resource that limits the run. Get their go, and `set` the settled scope as `agreed` on `run`.
After that, own the run.

Propose a `level` for each item from the `levels` table, with one line of reason and a number
where possible, such as the callers of the changed functions. Judge what the change does with
its feature flag on. Decide by impact, risk, callers and how hard it is to undo, not by the size
of the text. Take the higher level only when one of these is unknown after a look at the callers,
or is really higher, never because two descriptions fit. The level sets the effort of every
phase, also how many agents and rounds run. The go covers the levels too.

When the user leaves the run alone, such as overnight, offer to run the rest under
`tol:usage-loop` with its caps, because this skill does not watch the usage limits. Offer it in
the summary before the go, or when they say later that they leave. A goal or similar prompt that
you write for such a run has two valid ends: the work is done, or the user is back and a question
to them is open. When the user returns, tell them once how to end the goal.

In a headless run, save the state and end your turn with the open questions.

## 3. Run each item

Set up `workspace`, then take the item through the rest of `order`.

| Phase | Who runs it |
|---|---|
| `design`, `implement`, any phase a config layer added | One fresh agent. It reads [brief.md](brief.md) first |
| `review`, `test` | You, when the slot is bound to a skill, because that skill starts its own agents. Otherwise one fresh agent that wrote none of the code |

- Give each agent only what it cannot find: the branch, the item, its acceptance checks with
  ids, the settled decisions, the design path, the slot's binding, and its own result file in
  the run folder.
- Reports and remembered facts are claims. Check one before it goes into a prompt, or write
  it as "find the cause of <symptom>". Run one existing test at a test location you name.
- Parallel agents each get their own worktree, port, browser session and output folder. You own
  what they share, such as a build or the running app: give it to one agent at a time, and use
  the wait for work that does not depend on it.
- **Long jobs:** when the user asks for the status, read the progress file that the agent's result
  file names. Queue a message to an agent that waits for a job: it has no running turn to steer.
- **Join the groups:** when the items of a group passed `review` and `test`, merge the group's
  branch into the run's branch yourself, before any later phase. Never merge into a branch that
  this run did not create. On a conflict, abort. Start the merge of the run's branch in the
  group's worktree instead, let an agent resolve and commit it there, then review and test again.
  Remove a merged worktree without `--force`. After the last merge, run the repo's tests on the
  run's branch. A failure goes back to the item that caused it.
- **An approved prototype** is the source of truth. Give agents the prototype itself, not a
  summary. The design adds only what the prototype cannot show.
- **A spec that replaces `design`:** before `implement`, have one agent check each statement
  the spec makes about existing code.
- **Level:** pass its `review` and `test` text to those phases with the slot's instructions.
  When the correctness lens is off, a light item gets the configured lenses. Raise the level
  when the work shows a reason, or when a changed file matches `deep_paths`. An item
  raised to deep stops before its next code change and goes back to `design`.
- **A deep item** needs two approvals, each through its own `ask` with `approves`, after you
  recorded what it approves. After `design`: show the design, the main option it rejects and
  how to undo the change (`approved_approach`). The same answer serves a `design` gate. After
  the last test round: first `ask` the user to accept each gap, and record the answers in a
  new round. Then show the evidence per acceptance check, the gaps and the open risks
  (`approved_result`). An answer that is not a clear yes leaves the field empty. In a headless
  run, end your turn with the open question.
- **Gate:** after a phase listed in `gates`, show its output, `ask` and wait.
  Keep other items moving.
- **Proof for a bug:** after `implement`, run this yourself from the folder the tests run in:
  `python3 "${CLAUDE_PLUGIN_ROOT}/skills/test/scripts/fails_on_base.py" --expect "<the bug's full failure message>" <commit before the fix> <test files> -- <test command>`.
  Exit 0: store `fails` in `base_proof` with the command, the exit code and the `line:` that
  it prints. Exit 1: back to the implementer. Exit 2: read the output and correct the call.
  When the test needs a built app that a fresh worktree cannot make, use "Proof in a built app"
  in `${CLAUDE_PLUGIN_ROOT}/skills/test/SKILL.md`. Reproduce the bug before `implement`, and
  store `fails` from the saved output, with the base commit in `reason`.
  Only when the fix changes no behavior, or the bug needs something this machine lacks, store
  `none` with that reason. `test` reuses this result unless the test changed.
- **Review:** say that changes are expected, so an empty scope is an error. `review: error` is
  not a clean review: record it and run the round again.
- **Test:** pass the acceptance checks with their ids, and record every check with its `ac`. For
  a repeated test, build the list from the checks in the record: each one runs again under the
  same title (else name the old one in `was`), or becomes a gap. When the repo has no tests, or they cannot run here, record
  `not run` and `ask` the user to accept it.
- **Findings:** check each one against the code before you act on it, since reviewers are
  wrong at times. Send accepted findings to an agent, never fix them yourself. Then review the
  fix: give its commits and the earlier findings, and say it is a fix. A deep item also gets
  its configured lenses again. Then test again. Run the full review instead when the diff
  grew past the planned files, added a dependency, or changed data or permissions.
- **Stop fixing** after `rounds`, or when the script prints `STOP`. Show what is open and
  propose a smaller change that ends the cycle.
- **`stops`** pause the item at any time.
- **A choice the scope did not settle:** take the smaller, reversible option and record it in
  `decisions` with `by: "orchestrator"`. Use `by: "user"` only for what the user really said.

An item without code changes skips `implement` and `review`, but not `test`.

Then `set` the phase to `ready`. The script refuses while something is missing: do that work,
or `ask` the user to accept the gap. Never change an entry only to get past a refusal.

## 4. Finish

Leave the run's branch unmerged, and unpushed unless a configured phase says to push. In a few lines, give the user: the branch, each item
with its result and its evidence, the gaps, decisions you made for them, what is open, and
what went badly in the run, merged by cause from the agents' reports.

## After an interruption

`state.json` is the record, not the conversation. Read it and compare it with `git log`.

1. When this text is gone after a context compaction, read `SKILL.md` in the folder that the
   record names as `skill`. In that file `${CLAUDE_SKILL_DIR}` is this folder,
   `${CLAUDE_PLUGIN_ROOT}` is two levels above it, and `${CLAUDE_PROJECT_DIR}` is `repo`. Run
   its config command with these paths, and apply the `key=value` settings in `scope`.
2. Contact each `agent` marked in `now` before you start a replacement, then check its result
   file and its commits. Two agents on the same item damage each other's work.
3. Record and apply the answers that arrived in the meantime before any new work.
4. In a headless run, start every agent in the foreground, because the process can end while
   background agents run.
5. Read the output of a new wait loop once, soon after it starts. A loop with an error looks
   the same as one that waits.

## The record

You are the only writer of `state.json`, and only through the script:

`python3 "${CLAUDE_SKILL_DIR}/scripts/state.py" <command> <run folder> [target] [file]`

- Run it once without arguments: it prints the commands, each field and the allowed values.
- The input is JSON in a file, or in a quoted heredoc in Bash. Never pipe it from PowerShell,
  because that damages accents.
- Give review and test agents, also those that a bound skill starts, the `reviews` or `tests`
  fields that the script prints. Each writes its part as JSON in those fields to its result file,
  or returns the JSON when it cannot write files. Check the parts against the evidence, join them
  into one entry per round, and pass that file to `append`.
- Update it at every phase change, dispatch, result, question and answer, when it happens and
  not in one batch later: the script ties a review or a test to the last commit and the level.
- Every question to the user goes through `ask`, with your recommended option and what the
  user will see with each one. Record the reply with `answer` in the user's own words.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, or the user corrects you, record it at once with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons orchestrate <what happened>`. Keep the items in progress running while a draft waits for the user's approval. At the end, check that no lesson was missed, and give the number of filed lessons with their links. No lesson: say nothing about it.
