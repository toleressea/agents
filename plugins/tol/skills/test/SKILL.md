---
name: test
description: Test a change or reproduce a bug through configurable stages (static, unit, integration, smoke, e2e, or the repo's own), each bound to the repo's command, another skill, or plain instructions, per user, per repo, or per run. Use when asked to test, verify, or prove a change works, or when another skill needs a test step.
argument-hint: "[dry-run] [key=value ...] [what to test]"
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *)
---

# /tol:test

Arguments: $ARGUMENTS

## Config

!`python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" tol test "${CLAUDE_SKILL_DIR}" "${CLAUDE_PROJECT_DIR}"`

If the block above is missing (another agent, or the command did not run), read
`config.toml` next to this file, then `~/.agents/config/tol/test.toml` and
`.agents/config/tol/test.toml` in the repo, and merge them as the convention says.

## Steps

1. **Target.** What to test: the arguments, else the uncommitted changes plus
   commits not on the default branch. For a bug, the target is a reproduction:
   the stage that reproduces it must fail before a fix and pass after.
2. **Stages.** Run each stage in `order` that is still in the effective config.
   - Run it inline, unless it is bound to a skill: then invoke that skill with the
     target and the stage's instructions.
   - Before `smoke` and `e2e`, show that the build under test is newer than the last
     changed source file, or build again.
   - Record `pass`, `fail`, or `none-found`, the command or method, and evidence.
   - Never mark a stage `pass` without output that shows it ran.
   - For a test stage, record the command, the number of tests that ran and the output line
     that shows the number. Zero tests is never a `pass`: it is `none-found` when the stage has
     no tests, else `fail`. When it is cheap, compare the number with the base branch.
   - Do not pipe a test command into `tail` or another command: its exit code is then lost.
   - `fail_fast = true`: stop at the first `fail`.
3. **Fix.** `off`: skip. `ask`: offer fixes for the failures and wait.
   `apply`: fix, rerun the failed stage and every stage before it, up to `rounds` times.
4. **Report.** A table: stage, result, command or method, evidence. Then one line:
   `tests: fail` with the first failure when a stage failed, `tests: not run` when no stage
   ran any test (also when `static` passed, and the table still shows that), else `tests: pass`.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons test <what happened>`. No lesson: skip this step.
