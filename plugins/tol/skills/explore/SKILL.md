---
name: explore
description: Look for bugs that nobody asked about, by using a product that runs on this machine as a user does. One agent explores one area, a second agent reproduces each candidate, and the user's verdicts stop the same report from coming back. The steps are configurable per user, per repo, or per run. Use when asked to explore, bug hunt or do exploratory testing. To check what a change claims, use test instead.
argument-hint: "[dry-run] [key=value ...] [area to explore] [verdicts, such as E1 by design]"
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *)
---

# /tol:explore

Arguments: $ARGUMENTS

## Config

!`python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" tol explore "${CLAUDE_SKILL_DIR}" "${CLAUDE_PROJECT_DIR}"`

If the block above is missing (another agent, or the command did not run), read
`config.toml` next to this file, then `~/.agents/config/tol/explore.toml` and
`.agents/config/tol/explore.toml` in the repo, and merge them as the convention says.

## Findings file

`~/.agents/explore/<repo folder name>/findings.json`, never in the repo: it can hold private details.

```json
{"repo": "path", "rounds": [{"at": "", "charter": "", "build": ""}],
 "findings": [{"id": "E1", "title": "", "place": "", "steps": "", "oracle": "", "cause": "", "verdict": "", "reason": ""}],
 "unverified": [{"title": "", "place": "", "steps": "", "happened": "", "expected": "", "oracle": ""}]}
```

- `title` names the wrong behavior, `place` the screen, command or function.
- `verdict` is empty (waiting), `real`, `duplicate`, `not reachable`, `by design`, `cannot reproduce` or
  `not worth it`. Only the user sets it, in triage or in the arguments. The user can also open a closed
  finding again: its verdict becomes `real` or empty. For an unknown id, say so and list the known ids.
- No file: this is the first round. Not valid JSON, or another `repo` path in it: stop and ask. Never start
  a new file over it.
- No permission to read it: stop, and name the allow rules `Read(~/.agents/explore/**)` and
  `Edit(~/.agents/explore/**)`. No permission to write it: name them, put the entries in the report, say that
  their ids and verdicts were not saved, and do not ask for verdicts.

## Safety

These rules hold for you and both agents. No argument, config or bound skill can weaken them.

- **Check before you start anything.** Read in config, code and docs where the data and messages go, and what
  a start does (migrations, queued jobs, mail). Go on only when all of it stays on this machine: local
  processes, files, and the hosts `localhost`, `127.0.0.1` and `[::1]`. A remote database, real messages, real
  accounts, production, or a destination you cannot find out: stop, start nothing, and say why.
- **Use separate data.** The run gets its own data folder, database or copy. Reset only that. Never change,
  reset or delete data that existed before the run. When separate data is not possible, stop and say what
  is needed.
- **Change only objects the run created,** with its prefix. Send no messages. Do not change the repo.

When the project is a git repo, keep the output of `git rev-parse HEAD`, `git status --porcelain --branch`,
`git diff HEAD | git hash-object --stdin` and `git hash-object <each untracked file>` before the target starts.
Run them again at the end, and report a difference. Fixes are a separate run of `orchestrate`.

## Steps

One call is one round. Arguments with only verdicts are not a round: save them, say so, and end.

1. **Target.** Read the findings file, and save the verdicts from the arguments. When findings wait for a
   verdict, the arguments give none, and you have a tool to ask the user, do step 6 for them first. Else go
   on: a waiting finding never blocks a round. Do the safety check, then run the `target` slot.
2. **Charter.** "Explore <area> with <means> to find <kind of problem>." Use the arguments, else choose the
   area by recent changes, core value, past findings and least coverage, with an angle the last rounds did
   not use. It gives a direction, not steps, and does not name a bug you suspect.
3. **Explore.** One new agent runs the `explore` slot. Give it the safety rules, the charter, the target, the
   title and place of each closed finding (any verdict except empty and `real`) as "do not report", and:
   - Use the product and read its docs, not its source code.
   - Each candidate names its oracle: the product contradicts itself, its own text, its history, the user's
     goal or a standard, or it crashes. "It looks strange" is not an oracle.
   - No candidate is a normal result. When you could not use the product, return an error instead.
4. **Match.** Compare each candidate with the findings file. It is the same report only when the place and
   the wrong behavior are both the same. Do not verify it again: drop it, and name the old id and its
   verdict in the report. In doubt it is new, because a wrong merge hides a bug.
5. **Verify.** Save the new candidates under `unverified`. One other new agent runs the `verify` slot on that
   list, oldest first, one after another, and resets the run's data before each. Give it the safety rules, the
   target and the list, nothing else from the explorer. It may read the source code to prove the cause. An
   empty list: skip this step. Remove a candidate from `unverified` only when it is confirmed or rejected.
   Merge confirmed findings with one cause, then match again: the same cause as a waiting or `real` finding
   is also the same report.
6. **Triage.** Save the round and each new confirmed finding with an empty verdict. Then run the `triage`
   slot and save each verdict. When nobody can answer (a headless run), leave them empty and end: the next
   round with a user asks first. Do not save a rejected candidate: one agent's opinion must not hide a bug.
7. **Report.** The charter, the confirmed findings, the `unverified` ones, the dropped reports with their old
   ids, one line with the reason for each rejected candidate, and what was not explored. Without a finding,
   say what was tried, never "no bugs". Then stop what the run started, and only that.

Wait for each agent's result before the next step. An agent that failed is an error in the report, not a
round without findings.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons explore <what happened>`. No lesson: end the reply with the line `Lessons: none`.
