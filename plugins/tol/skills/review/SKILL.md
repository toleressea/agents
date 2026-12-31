---
name: review
description: Review a code change through configurable lenses (correctness, tests, simplicity, security, docs, or the repo's own), verify each finding, and report. Each lens can be bound to another review skill or to plain instructions, per user, per repo, or per run. Use when asked to review a diff, a branch, or uncommitted changes, or when another skill needs a review step.
argument-hint: "[dry-run] [key=value ...] [free text]"
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *)
---

# /tol:review

Arguments: $ARGUMENTS

## Config

!`python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" tol review "${CLAUDE_SKILL_DIR}" "${CLAUDE_PROJECT_DIR}"`

If the block above is missing (another agent, or the command did not run), read
`config.toml` next to this file, then `~/.agents/config/tol/review.toml` and
`.agents/config/tol/review.toml` in the repo, and merge them as the convention says.

## Steps

1. **Scope.** Build the diff the `scope` slot describes. If it is empty, report that with the checkout,
   branch and range you used, and stop. The result is `review: error` when the caller expected changes
   there. Note its commits (base and head sha) and its list of files. When the caller asks to review a fix
   for earlier findings, the scope is only the fix: its commits, or its uncommitted changes when the caller
   names them. Only the correctness lens runs, unless the caller says otherwise. When the config turns that
   lens off, run the lenses that are left.
2. **State before.** In the checkout under review, keep the output of `git rev-parse HEAD` and
   `git status --porcelain --branch`. With uncommitted changes in scope, also keep
   `git diff HEAD | git hash-object --stdin` and `git hash-object <each untracked file in scope>`, because
   status does not show a second edit.
3. **Lenses.** Run every lens in the effective config.
   - `parallel = true` and at least `inline_below` changed lines: one subagent per lens, all in one message.
     Give each the diff (or the exact commits and files), the lens binding, the output format below, and
     this rule: change nothing in the checkout, and read other commits with `git show` and `git diff`, never
     with `checkout`. Use an agent type without Edit and Write tools when there is one.
   - Subagents and at least `two_correctness_from` changed lines (0: never): run the correctness lens as two
     independent agents. One goes file by file, the other starts from each behavior a user can see. Both read
     the whole diff. Report them as one lens, which is an `error` when either one is.
   - `parallel = false`, or fewer changed lines than `inline_below`: run the lenses in order yourself.
   - Each lens returns findings: `file:line | severity | claim | evidence`. A lens with no findings says
     `none`. It also returns the files of the diff it read, and a lens skill that builds its own diff
     returns the commits it compared.
   - Compare both with the scope. A lens that failed, has no skill, returned no list, missed a file or read
     another diff is `error`, never `none`. Run it once more. If it fails again, the round is an error.
4. **Verify.** For each round in `verify.rounds`, give every finding to a fresh agent bound to the `verify`
   slot. It reads the code and returns `confirmed` or `rejected` with its reason. On a review of a fix, give
   it only findings that were not in an earlier round. Drop rejected findings. Merge duplicates across
   lenses and keep the lens names.
5. **State after.** Run the commands of step 2 again. A difference makes the round an error. Exception:
   another agent or the user works in the same checkout, the reviewed commits are still in the branch, and
   no file in scope changed. Then the review is valid, and you report the difference.
6. **Report.** First line: `review: done`, or `review: error` with the reason. Then each lens: `findings`,
   `none` or `error`, and the number of files it read. Then follow the `report` slot. Name the lens of each
   finding, and list rejected findings in one short line each so the user sees what was dropped.
7. **Fix.** `off`: stop. `ask`: offer to fix the confirmed findings and wait. `apply`: fix them, then show
   the diff.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons review <what happened>`. No lesson: end the reply with the line `Lessons: none`.
