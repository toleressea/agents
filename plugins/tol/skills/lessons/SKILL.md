---
name: lessons
description: Record a lesson about an agentic skill as a GitHub issue on the skills repo, so the daily review can turn it into a fix. Use at the end of any tol skill run that showed the skill was wrong, incomplete or wasteful, when another skill says to record a lesson, or when the operator says "record a lesson". Use with "review" to run the daily review now.
argument-hint: "[dry-run] [key=value ...] <skill> <what happened> | review"
shell: bash
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/bin/layers.py" *), Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/file_lesson.py" draft *), Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/file_lesson.py" file *)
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
2. **Write** one issue per lesson, and give each lesson one cause. Title: `<skill>: <the lesson in one line>`. Body:
   - what happened, with the evidence (exact error or instruction text)
   - the cause, and what it cost (time, tokens, a wrong result)
   - the current rule, quoted from the skill, or `none`
   - the suggested change. A rule that did not work is rewritten, not repeated in a second place. A change that weakens a check to save tokens is not a lesson: drop it.
3. **Remove private details.** The issue is public, and the session may be about a private project. Never attach pictures. Leave out project, person, film and host names, paths, URLs, code, secrets and transcript quotes. Describe the situation in general terms. A lesson that makes no sense without them is not filed. Then write the text to a temp file (title, empty line, body) and run `python3 "${CLAUDE_SKILL_DIR}/scripts/file_lesson.py" draft <file>`. It replaces secrets, email addresses and home folders, adds the footer, and prints the exact public text with its code. It is a safety net, not a scanner: it knows common secret formats and only the names in the user's `private_names`, so read its output again. With `confirm = "off"` nobody else reads it before it is public. The script reads `repo`, `label`, `confirm` and `private_names` from the user's config file only. `repo=`, `label=` or `confirm=` on the call do not reach it: say so when the user gives one.
4. **Look for the same lesson**: `gh issue list --repo <repo> --label <label> --state all --limit 200 --json number,state,title,body --jq '.[] | select(.title | startswith("<skill>:"))'`. Compare causes, not words. An open issue has it: stop, unless there is new evidence to add as a comment. Only a closed issue has it: file a new one only when it happened again after the fix, and name the old number. For a comment, write a file with the body only and run `draft <file> comment <issue>`. The daily run reads comments only from the operator's account.
5. **Confirm.** `ask`: show the whole output of `draft`, and end the turn. The user approves with a message that has a line with only `file <code>`. Yes, ok, please or sure may stand before it, and backticks and end punctuation are fine. Any other word or a question mark on that line refuses it. The last message with the code decides. An answer in a question dialog does not count, because the script reads only messages that the user typed in this session. When nobody can answer (a headless run or a subagent), put the output in the final reply. `off`: go on to step 6 at once, and do not show the draft or ask.
6. **File** it: `python3 "${CLAUDE_SKILL_DIR}/scripts/file_lesson.py" file <code>`. Report the URL in one line. When it refuses or fails, show its reason and the draft it prints. Never type the approval for the user, and never file with `gh` instead. To change the text, make a new draft: it gets a new code.

Recording never changes the skill itself and never delays the task the operator asked for.

## Review

`review` runs the daily review now: `python3 "${CLAUDE_SKILL_DIR}/scripts/daily.py" run`, in the background, because it can take up to 45 minutes. It prints its result and writes no dated log. Report the PR URL, or the reason it made none. Only one run works at a time.

The session hook runs the same script once a day. It starts a paid Claude session only when there is a lesson, or a comment by the operator on an open lesson, newer than the last review. Lessons that an open lessons PR already decided are left out. The session can edit files in a temporary clone and has no shell. The script refuses the result when it changes the lessons scripts or config, the hooks, or any other file outside the allowed paths, when an issue does not have exactly one decision, and when files changed but no issue is fixed. Then it pushes the branch, opens the PR and closes duplicates. It never merges.

- Logs of the session hook: `~/.agents/lessons/<date>.log`.
- A failed run shows one line at the next session start. A run that failed before its PR was open is tried again the next day. A duplicate that could not be closed is not tried again: close it by hand.
- To reject a lesson for good, close its issue as well as the PR.

🤖 Generated with stochastic optimism by clankers 🤖
