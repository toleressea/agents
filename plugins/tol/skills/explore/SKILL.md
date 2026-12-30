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
 "findings": [{"id": "E1", "title": "", "place": "", "steps": "", "oracle": "", "cause": "", "verdict": "", "reason": ""}]}
```

- `title` names the wrong behavior, `place` the screen, command or function.
- `verdict` is empty (waiting), `real`, `duplicate`, `not reachable`, `by design`, `cannot reproduce` or
  `not worth it`. Only the user sets it, in triage or in the arguments. The user can also open a closed
  finding again: its verdict becomes `real` or empty.
- Not valid JSON, or another `repo` path in it: stop and ask. Never start a new file over it.
- No permission to read it: stop, and name the allow rules `Read(~/.agents/explore/**)` and
  `Edit(~/.agents/explore/**)`. No permission to write it: finish the round, and put the entries that were
  not saved in the report.

## Steps

One call is one round. Agents and you do not change the repo: when it is a git repo, compare `git rev-parse HEAD`
and `git status --porcelain` before and after, and report a difference. Fixes are a separate run of `orchestrate`.

1. **Target.** Read the findings file. Save the verdicts from the arguments. When findings wait for a
   verdict, the arguments give none, and you have a tool to ask the user, do step 6 for them first. Else go
   on: a waiting finding never blocks a round, and step 4 matches it. Then run the `target` slot. Go on
   only when the product runs on this machine: a local process, or a URL with the host `localhost`,
   `127.0.0.1` or `[::1]`. Check where its data and messages go. Stop before you start any agent when it
   uses a remote database, sends real messages, or holds real accounts. No argument or config changes this
   rule.
2. **Charter.** "Explore <area> with <means> to find <kind of problem>." Use the arguments, else choose the
   area by recent changes, core value, past findings and least coverage, with an angle the last rounds did
   not use. It gives a direction, not steps, and does not name a bug you suspect.
3. **Explore.** One new agent runs the `explore` slot. Give it the charter, the target, the title and place
   of each closed finding (any verdict except empty and `real`) as "do not report", and these rules:
   - Use the product and read its docs, not its source code. The cause is the verifier's job.
   - Change only objects you created, with the prefix. Do not change the repo or send messages.
   - Each candidate names its oracle: the product contradicts itself, its own text, its history, the user's
     goal or a standard, or it crashes. "It looks strange" is not an oracle.
   - No candidate is a normal result. When you could not use the product, return an error instead.
4. **Match.** Compare each candidate with the findings file. It is the same report only when the place and
   the wrong behavior are both the same. Do not verify it again: drop it, and name the old id and its
   verdict in the report. In doubt it is new, because a wrong merge hides a bug.
5. **Verify.** One other new agent runs the `verify` slot on the candidates one after another, and resets the
   target before each. It gets the same rules, and for each candidate only the title, place, steps, what
   happened, what was expected and the oracle. No candidates: skip this step. Merge confirmed findings with
   one root cause, then match again, because the cause is known now.
6. **Triage.** Save the round and each new confirmed finding with an empty verdict. Then run the `triage`
   slot and save each verdict. When nobody can answer (a headless run), leave them empty and end: the next
   round with a user asks first. Do not save a rejected candidate: one agent's opinion must not hide a bug.
7. **Report.** The charter, the confirmed findings, the dropped reports with their old ids, one line with the
   reason for each rejected candidate, and what was not explored. Without a finding, say what was tried,
   never "no bugs". Then stop what the run started, and only that.

Wait for each agent's result before the next step. An agent that failed is an error in the report, not a
round without findings.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons explore <what happened>`. No lesson: skip this step.
