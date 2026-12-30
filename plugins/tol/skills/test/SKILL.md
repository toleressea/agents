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
   the stage that reproduces it must fail before a fix and pass after. When the fix exists,
   prove the first half with the new or changed test files, from the folder the tests run in:
   `python3 "${CLAUDE_SKILL_DIR}/scripts/fails_on_base.py" <commit before the fix> <test file>... -- <test command>`.
   It uses a temporary worktree, so never switch the checkout to the old commit.
   Exit code 0: they fail there. 1: they pass there, so they do not prove the fix, and the
   bug's check is `failed`. 2: could not run. Read the output: an import error is not the bug.
   When no test can fail there, for example for a config fix, record the reason.
2. **Checks.** Stop here and write the list of checks as text to the user. Run no test, probe or
   helper before that text: a check written after the output copies the output. One check per
   thing that must be true. A feature with several entry points gets one check for each. Input and error handling gets one for
   each class of input. When the caller gives acceptance checks with ids (`AC1`), each id gets
   its own check with that one id in the title. Each check has:
   - **Oracle:** the independent source of the expected value: the requirement, what the user
     sees, the stored record, or the same request against the old code. Never the change's description,
     its code or its own output. When results differ from the old code, run the old code
     several times first, because it may differ from itself.
   - **Precondition:** the state the check needs, and one command that proves the state exists.
     When it is missing, create it, or mark the check `not_verified`, never `failed`.
3. **Stages.** Run each stage in `order` that is still in the effective config, with the checks
   it can answer.
   - Run it inline, unless it is bound to a skill: then invoke that skill with the
     target, its checks and the stage's instructions.
   - Before `smoke` and `e2e`, show that the build under test is newer than the last
     changed source file, or build again. When possible, also show something only the new code does.
   - Record `pass`, `fail`, or `none-found`, the command or method, and evidence. Never mark
     a stage `pass` without output that shows it ran.
   - For a test stage, record the number of tests that ran and the output line that shows it. Zero tests is never a `pass`: it is `none-found` when the stage has
     no tests, else `fail`. When it is cheap, compare the number with the base branch.
   - Do not pipe a test command into `tail` or another command: its exit code is then lost.
   - Observe what the check claims. "The page loaded" and "no errors" prove nothing about a
     feature. A mocked response proves rendering only. Open each screenshot before you cite it.
   - A probe script prints every error it catches: an empty result can hide one.
   - `fail_fast = true`: stop at the first `fail`, so never join two stages in one command.
4. **Status.** Each check ends as `verified`, `failed` or `not_verified`. A check that nobody
   observed, also because `fail_fast` stopped the run, is `not_verified` with a reason and a tier:
   - `MUST`: an acceptance check, or a changed code path.
   - `SHOULD`: regression risk next to the change, such as other callers.
   - `COULD`: a low-risk extra.
   - `WONT`: left out on purpose. Name the user's answer that accepted it, else use another tier.
5. **Fix.** `off`: skip. `ask`: offer fixes for the failures and wait.
   `apply`: fix, rerun the failed stage and every stage before it, up to `rounds` times.
6. **Report.** Gaps first: each `not_verified` check with its tier and reason, `MUST` at the top,
   or `gaps: none`. Then a table: check, oracle, precondition, status, evidence. Then a table:
   stage, result, command or method, evidence. Then one line:
   `tests: fail` with the first failure when a stage or check failed, `tests: not run` when no stage
   ran any test (also when `static` passed, and the table still shows that), else `tests: pass`.
   Add the number of open `MUST` gaps to that line when there are any.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons test <what happened>`. No lesson: skip this step.
