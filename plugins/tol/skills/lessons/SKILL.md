---
name: lessons
description: Record a lesson about an agentic skill as a GitHub issue on the skills repo, so the daily review can turn it into a fix. Use at the end of any tol skill run that showed the skill was wrong, incomplete or wasteful, when another skill says to record a lesson, or when the operator says "record a lesson". Use with "review" to run the daily review now.
argument-hint: "[dry-run] [key=value ...] <skill> <what happened> | review"
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *)
---

# /tol:lessons

Arguments: $ARGUMENTS

## Config

!`python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" tol lessons "${CLAUDE_SKILL_DIR}" "${CLAUDE_PROJECT_DIR}"`

If the block above is missing (another agent, or the command did not run), read
`config.toml` next to this file, then `~/.agents/config/tol/lessons.toml` and
`.agents/config/tol/lessons.toml` in the repo, and merge them as the convention says.

## Record

1. **Capture.** Apply the `capture` slot. Nothing kept: say nothing and return to the calling skill.
2. **Write** one issue per lesson. Title: `<skill>: <the lesson in one line>`. Body: what happened, the evidence (exact error or instruction text), and the suggested change to the skill.
3. **Remove private details.** The issue is public, and the session may be about a private project. Never attach pictures. Leave out project, person, film and host names, paths, URLs, code, secrets and transcript quotes. Describe the situation in general terms. A lesson that makes no sense without them is not filed.
4. **Look for the same lesson**: `gh issue list --repo <repo> --label <label> --state open --search "<skill> <keywords>"`. Already there: stop, unless there is new evidence to add as a comment. The daily run reads comments only from the operator's account.
5. **Confirm.** `ask`: show the exact title and body, and wait. When nobody can answer (a headless run or a subagent), put the draft in the final reply and do not file it.
6. **File** it: write the body to a temp file, then `gh issue create --repo <repo> --label <label> --title "<title>" --body-file <file>`. End the body with `🤖 Generated with stochastic optimism by clankers 🤖`. Report the URL in one line.

Recording never changes the skill itself and never delays the task the operator asked for.

## Review

`review` runs the daily review now: `python3 "${CLAUDE_SKILL_DIR}/scripts/daily.py" run`, in the background, because it can take up to 45 minutes. Report the PR URL, or the reason it made none.

The session hook runs the same script once a day. It starts a paid Claude session only when there are lessons newer than the last review, and no lessons PR is still open. The session can edit files in a temporary clone and has no shell. The script pushes the branch, opens the PR and closes duplicates. It never merges.

- Logs: `~/.agents/lessons/<date>.log`. A failed run is tried again the next day.
- To reject a lesson for good, close its issue as well as the PR.

🤖 Generated with stochastic optimism by clankers 🤖
