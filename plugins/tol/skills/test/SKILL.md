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
2. **Checks.** Write them before you run anything, one per thing that must be true. A feature
   with several entry points gets one check for each. Input and error handling gets one for
   each class of input. Each check has:
   - **Oracle:** the independent source of the expected value: what the user sees, the stored
     record, a spec, or the same request against the old code. Never the change's description,
     its code or its own output. When results differ from the old code, run the old code
     several times first, because it may differ from itself.
   - **Precondition:** the state the check needs, and one command that proves the state exists.
     When it is missing, create it, or mark the check `not verified`, never `failed`.
3. **Stages.** Run each stage in `order` that is still in the effective config, with the checks
   it can answer.
   - Run it inline, unless it is bound to a skill: then invoke that skill with the
     target, its checks and the stage's instructions.
   - Before `smoke` and `e2e`, show that the build under test is newer than the last
     changed source file, or build again. When possible, also show something only the new code does.
   - Record `pass`, `fail`, or `none-found`, the command or method, and evidence.
   - Never mark a stage `pass` without output that shows it ran.
   - For a test stage, record the command, the number of tests that ran and the output line
     that shows the number. Zero tests is never a `pass`: it is `none-found` when the stage has
     no tests, else `fail`. When it is cheap, compare the number with the base branch.
   - Do not pipe a test command into `tail` or another command: its exit code is then lost.
   - Observe what the check claims. "The page loaded" and "no errors" prove nothing about a
     feature. A mocked response proves rendering only. Open each screenshot before you cite it.
   - A probe script prints every error it catches: an empty result can hide one.
   - `fail_fast = true`: stop at the first `fail`.
4. **Fix.** `off`: skip. `ask`: offer fixes for the failures and wait.
   `apply`: fix, rerun the failed stage and every stage before it, up to `rounds` times.
5. **Report.** A table: stage, result, command or method, evidence. A second table: check,
   oracle, precondition, result, evidence. Then one line:
   `tests: fail` with the first failure when a stage or check failed, `tests: not run` when no stage
   ran any test (also when `static` passed, and the table still shows that), else `tests: pass`.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons test <what happened>`. No lesson: skip this step.
