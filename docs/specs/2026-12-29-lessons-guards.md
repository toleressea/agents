# lessons-guards: scripts enforce the lessons rules

## Today

- `daily.py` runs `git add --all` after the session. "Do not change the scripts or hooks" is only in the prompt.
- `check()` drops bad issue numbers without a word. Skipped lessons exist only in free text.
- The start condition is `max(numbers) <= seen`, so a comment on an old issue starts nothing.
- A failure is only in the log. The skill files with a plain `gh issue create`.

## What can prove an approval

| Option | Result |
|:---|:---|
| `CLAUDE_CODE_ENTRYPOINT` | Rejected. It is inherited, and is absent from the part of the environment docs that was read. `CLAUDE_CODE_SESSION_ATTENDED` was `0` in an agent of an interactive T3 Code session, so it does not help either |
| A code from a dry run, given back when filing | Proves the filed text is the printed text. An agent can do both steps alone, so this is not an approval |
| A hook that returns `ask` | The harness asks a person, and the docs say a `-p` run with nobody to answer is denied. Rejected for now: the script cannot tell if the hook ran, and the hook would inspect shell commands in every session |
| **A code that must appear in a message from the user (chosen)** | The script reads the session's transcript. A `claude -p` run has no later message, so it is refused |

## Filing: `skills/lessons/scripts/file_lesson.py`

`draft <file> [comment <issue>]` reads a UTF-8 file: title, empty line, body. A comment has no title.
It redacts, adds the footer, saves the draft in `~/.agents/lessons/drafts/<code>.json`, and prints the
target repo, the exact text, what was replaced, and: `To approve, the user types: file <code>`. The code is
the first 8 hex digits of the SHA-256 of repo, label, issue, title and body.

`file <code>` loads the draft, computes the code again, and refuses on a difference. Then it needs one of:

- `confirm = "off"` in the **user's** file. The script uses `load_config()`, which skips the repo layer.
- An approval in `<config dir>/projects/*/<CLAUDE_CODE_SESSION_ID>.jsonl`, where the config dir is
  `CLAUDE_CONFIG_DIR` or `~/.claude`. No variable, or not exactly one transcript, means refused.

An approval is a line that is only `file <code>`, optionally after yes, ok, please or sure, with backticks and
end punctuation allowed. The last message with the code decides. The entry must be a message that the user
typed: type `user`, or an `attachment` of type `queued_command` with `commandMode` `prompt` (typed while the
agent works). It has no `isMeta`, `isSidechain`, `isCompactSummary` or tool result, `origin.kind` is absent or
`human`, and its text does not start with `<` or `[`. A text block that starts with `<ide_` is ignored.

It runs `gh issue create` or `gh issue comment` with `--body-file -` and prints the URL. When refused, or when `gh`
fails, it prints the reason or the message of `gh`, then the draft, and exits 1. The draft file
stays until filing works. After a timeout it says to look for the issue before a second try.

A test of this filter on a real T3 Code transcript kept the user's messages. It dropped tool
results, task notifications, messages from other agents, and command expansions.

**What it cannot prove:** that the person read the text, or that a message sent into the session by a
tool came from a person. The transcript format is not documented, so a change can make the script
refuse everything. It then fails closed, with the draft on screen. An agent can still call `gh` itself.
A terminal session was not in the sample, so test one before release.

**Redaction** replaces, in this order: private key blocks, URLs with a password, `Key=value;` connection
strings, known token shapes (GitHub, GitLab, npm, Hugging Face, Stripe, Anthropic, OpenAI, Slack, AWS, Google,
JWT, `Bearer`), `Basic` and `Cookie` headers, `curl -u`, values after `password`, `secret`, `token` or `api_key`,
email addresses, and home folders (Windows, Git Bash, macOS, Linux, and the real home path). It cannot see private names, so the user still reads the text.

## The daily run

- **Allowed paths.** After `git add --all`, read `git diff --cached --name-only --no-renames -z`. Without
  `--no-renames` a moved file shows only its new path (tested). Allow `README.md`, `docs/`,
  `plugins/tol/commands/` and `plugins/tol/skills/`, but not `skills/lessons/scripts/` or
  `skills/lessons/config.toml`. Compare in lower case. Anything else is refused before the commit, so
  hooks, `bin/layers.py`, plugin manifests and `.github/` are covered without a list of guards. The
  prompt names the same paths.
- **Decisions.** The result has `title`, `body` and `decisions`: `{number, decision, of, reason}` with
  `fixed`, `duplicate`, `covered`, `declined` or `needs_person`. `check()` raises when an issue is missing,
  unknown or listed twice, when `of` is not an input issue, is the issue itself or is a duplicate too,
  or when something is `fixed` and no file changed, or the other way round. The script writes
  the decision list into the PR.
- **New evidence.** A new file `seen-at` holds the newest `createdAt` of the operator's issues and comments
  at the last review. `gh issue list --json` returns both times. The run starts when a newer one
  exists. The old `seen` file is ignored, which costs at most one extra run when issues are open.
- **Failure line.** Before the clone the run writes `~/.agents/lessons/failed` with "started, did not finish".
  An exception replaces it with one line, and a finished review deletes it. An earlier failure is written only when
  `seen-at` exists, so people without `gh` see nothing. At the next start the hook prints the line as
  `systemMessage` and `additionalContext`, then deletes it. It leaves a "did not finish" file under one hour alone.
- **One run at a time.** `~/.agents/lessons/lock` blocks a second run. A lock older than one hour is ignored.
  It holds the id of its run, and a run removes only its own lock.
- **The commit.** Git hooks are off, and the paths of the finished commit are checked again before the push.
- **Closing.** Only the script's own `Closes` lines close an issue. A close that fails does not stop the others.

The session keeps file tools only, reads only the operator's issues, and a person merges.

## Skill text

Steps 3, 5 and 6 of Record call the script. `allowed-tools` gets the `draft` command only. Add the content
rules: one cause per lesson, its cost, the current rule or `none`, rewrite a rule that did not work,
and decline a lesson that weakens a check to save tokens. The `fix` slot gets the last two.

## Files

`daily.py`, `file_lesson.py`, their tests, `skills/lessons/SKILL.md`, `config.toml`, `docs/lessons.md`.

## Tests

- Paths: allowed, hook, `layers.py`, manifest, workflow, other case, and a rename out of `hooks/`.
- Decisions: each refusal above, and one valid set. Two present tests of `check()` expect bad numbers to be
  dropped. Keep their inputs and expect a refusal.
- Start: new issue, new comment on an old issue, nothing new, a comment by someone else.
- Failure file: exception, fresh and old "did not finish", success, and shown once.
- Approval: a line that is only the command, and refused in each dropped kind of entry, with no transcript,
  and after a changed draft. `confirm = "off"` counts from the user layer only.
- Redaction: one sample per kind, built from parts so that secret scanners stay calm. `gh` failure prints its message and draft.

## Left out

The `ask` hook (add it if an agent bypasses the script), and a stop after repeated refused runs: a
refused run is paid again the next day, and the line at session start makes that visible.

🤖 Generated with stochastic optimism by clankers 🤖
