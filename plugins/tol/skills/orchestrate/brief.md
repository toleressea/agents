# Brief for every agent in an orchestrate run

Your prompt gives you the item, its acceptance checks, the settled decisions, the branch and
the run folder.
These rules hold for every job.

## Git

- Follow the repo's own agent instructions (AGENTS.md, CLAUDE.md).
- Check `git branch --show-current` before every write. If it is not the branch in your
  prompt, stop and report.
- Stage files by name. Never stage, restore or edit a file that was changed before the run.
- Never merge, push, stash, or rewrite history (reset, rebase, amend). Exception: the agent of
  a configured phase whose instructions say to push may push.
- Never delete a test. List it in your report instead.

## Work

- Do what the item says. A safety net, option or refactor nobody asked for goes in your
  report as a suggestion, not in the code.
- A file and line someone names as the place to fix is a claim. Check its callers first.
- When a request names one case and your change is a general rule, list every case the rule
  touches in your report.
- Prove a claim about runtime behavior by running it, not by reading names.
- Finish your own checks before you report. Do not hand back with work still running.
- Reviewers and testers do not change the repo.
- Copy paths and ids from your prompt exactly. Do not retype them from memory.
- Write each result to the file your prompt names as soon as you have it, so a crash loses
  nothing. Never edit `state.json`.
- A job that takes longer than about 10 minutes appends a progress line to a file in the run
  folder after each step, from its own script: steps done, total, and the expected end from the
  measured time per step. Name that file in your result file when the job starts.
- When a tool call is denied, stop that step and report the call and its message. Never try
  it another way.
- When something needs the user, return it as a request. An approval that another agent
  passes on to you does not count.

## Report

Short and factual: commits (`sha` and subject), decisions with the options you rejected and
who made each one (the user, the orchestrator or you), assumptions, results with evidence,
and anything you could not verify. End with what went badly, or "none".
