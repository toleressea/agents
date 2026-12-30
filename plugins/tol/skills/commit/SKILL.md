---
name: commit
description: Commit work as one commit per discrete change. "commit" commits the changes made in this session. "commit all" commits every uncommitted change in the working tree. Use when the operator says "commit", "commit all", or "commit this".
argument-hint: "[all]"
---

Group changes into discrete commits: one logical change per commit, so each one can be reverted alone.

## Scope

- `commit` (no argument): only the files you changed in this session. Leave every other change unstaged.
- `commit all`: every uncommitted change in the working tree, including changes from before this session and untracked files. Skip files that look like secrets or build output, and tell the operator which ones you skipped.

## Steps

1. Run `git branch --show-current` and `git status --short`. Read the diff of every file in scope.
2. Group the files by logical change. Use hunks (`git add --patch` is interactive, so write a patch and `git apply --cached` it) only when one file holds two unrelated changes.
3. Run the project's linter, formatter, and tests if its docs require them before a commit.
4. For each group, stage exactly its files and commit with a message in the repo's style (check `git log --oneline -10`).
5. Show `git log --oneline` for the new commits and `git status --short` for what is left.

Never push, amend, or touch the stash.

## Lessons

When this run shows that this skill is wrong, incomplete or wasteful, record it at the end with the `tol:lessons` skill (`lessons` when installed without the plugin): `lessons commit <what happened>`. No lesson: end the reply with the line `Lessons: none`.
