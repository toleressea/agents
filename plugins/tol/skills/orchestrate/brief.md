# Brief for every agent in an orchestrate run

Your prompt gives you the item, its acceptance checks, the settled decisions and the branch.
These rules hold for every job.

## Git

- Follow the repo's own agent instructions (AGENTS.md, CLAUDE.md).
- Check `git branch --show-current` before every write. If it is not the branch in your
  prompt, stop and report.
- Stage files by name. Never stage, restore or edit a file that was changed before the run.
- Never merge, push, stash, or rewrite history (reset, rebase, amend).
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

## Report

Short and factual: commits (`sha` and subject), decisions with the options you rejected,
assumptions, results with evidence, anything you could not verify, and what went badly.
