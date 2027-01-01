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

1. **Target.** What to test: the arguments, else the uncommitted changes plus commits not on the default
   branch. For a bug: a reproduction that fails before a fix and passes after.
   When a person can see, hear or feel the bug, save a recording or screenshots while you reproduce it,
   before the first fix: a typical case and the worst one, with their measured values and the commit, in the
   caller's run folder, else the temp folder. When recording costs time, measure in separate runs without it.
2. **Checks.** Before you run any test, probe or helper, write the list of checks to a file in the temp
   folder, with a command of its own: a check written after the output copies the output. One check per
   thing that must be true, one for each entry point of a feature, and one for each class of input or error.
   When the caller gives acceptance checks with ids (`AC1`), each id gets its own check with that one id in
   the title. For a bug that has a fix, one check is the proof: its test fails without it. Each has:
   - **Oracle:** the independent source of the expected value: the requirement, what the user sees, the
     stored record, or the same request against the old code. Never the change's description, its code or
     its own output. When results differ from the old code, first run the old code twice: it may vary.
   - **Precondition:** the state the check needs, and one command that proves the state exists. When it is
     missing, create it, or mark the check `not_verified`, never `failed`.
3. **Stages.** Run each stage in `order` that is still in the config, with the checks it can answer.
   - Run it inline, unless it is bound to a skill: then pass that skill the target, checks and instructions.
   - Before any stage that runs compiled code, `unit` and `integration` included, show that the exact library
     or program that the stage loads is newer than the last changed source file, or build it again. The
     output of another build proves nothing. When possible, also show something only the new code does.
   - Record `pass`, `fail`, or `none-found`, the command or method, and evidence. Never mark a stage `pass`
     without output that shows it ran.
   - For a test stage, record the number of tests that ran and the line that shows it. Zero tests is
     `none-found` when the stage has no tests, else `fail`, never `pass`. When cheap, compare with the base.
   - **Proof of a bug's test:** in the stage that holds the test, run from the folder the tests run in:
     `python3 "${CLAUDE_SKILL_DIR}/scripts/fails_on_base.py" --expect "<text>" <commit before the fix> <test file>... -- <test command>`.
     The text is the bug's full failure message, such as `assert 0 == 4`, never a bare value or a test name.
     It uses a temporary worktree: never switch the checkout. A fix without a test gets a temporary one,
     deleted after. Exit code 0: `verified`, `proof: fails` with the `line:` it prints. 1, the test passes
     there: `failed`, `proof: missing`. 2: read the output and correct the call. Still 2: `not_verified`,
     `MUST`, `proof: missing`. Only when the fix changes no behavior, or the bug needs something this
     machine lacks: `not_verified`, `SHOULD`, `proof: none` with that reason.
   - **Proof in a built app:** only when the test needs a build or imported assets that a fresh worktree
     cannot make. Run the scenario on a build of the commit before the fix, and show that the build is from
     that commit. Save the command, the exit code (not 0), the line with the bug's full failure message and
     the commit. Then run the same scenario on a build with the fix. Fails before and passes after:
     `verified`, `proof: fails` with that line. Any part missing: `not_verified`, `MUST`, `proof: missing`.
     When the fix changes the limit that the scenario asserts, report the old measured value next to the
     new limit.
   - Do not pipe a test command into `tail` or another command: its exit code is then lost.
   - Observe what the check claims. "The page loaded" and "no errors" prove nothing about a feature. A
     mocked response proves rendering only. Open each screenshot before you cite it.
   - A probe script prints every error it catches: an empty result can hide one.
   - `fail_fast = true`: stop at the first `fail`, so never join two stages in one command.
4. **Status.** Each check ends as `verified`, `failed` or `not_verified`. A check that nobody observed, also
   because `fail_fast` stopped the run, is `not_verified` with a reason and a tier:
   - `MUST`: an acceptance check, or a changed code path.
   - `SHOULD`: regression risk next to the change, such as other callers.
   - `COULD`: a low-risk extra.
   - `WONT`: left out on purpose. Name the user's answer that accepted it, else use another tier.
5. **Fix.** `off`: skip. `ask`: offer fixes for the failures and wait. `apply`: fix, up to `rounds` times. A
   code change makes every earlier result out of date: run all stages again, and set each status from that
   run.
6. **Report.** Gaps first: each `not_verified` check with its tier and reason, `MUST` at the top, or
   `gaps: none`. For a bug that has a fix, the `proof:` line. Then two tables: check, oracle, precondition,
   status, evidence, and stage, result, command or method, evidence. Then one line: `tests: fail` with the
   first failure when a stage or check failed or the proof is `missing`, `tests: not run` when no stage ran
   any test (also when `static` passed), else `tests: pass`. Add the number of open `MUST` gaps, if any.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons test <what happened>`. No lesson: say nothing about it.
