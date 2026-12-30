[Back to the README](../README.md)

# Lessons

The skills improve from use. When a run shows that a skill is wrong or wasteful, the skill
calls `/tol:lessons`, which drafts an issue labelled `lesson` for this repo. The repo is public, so
a script replaces secrets, email addresses and home folders, and shows you the exact text.

To approve the text, send a message with a line that is only `file <code>`, with the code from the
draft. You may write yes, ok, please or sure before it. Any other word or a question mark on that
line refuses it, and your last message with the code decides. The script looks for the message in the
session's transcript, so an answer in a question dialog does not count.

When a session used a `tol` skill and no lessons check followed, a hook asks the agent for it at the end
of a turn. The agent then drafts a lesson, or replies `Lessons: none` or `Lessons: later` for a run that
goes on. After `later` the hook asks again, at most every 30 minutes. It cannot ask when you close the
session first.

The replacement is a safety net, not a scanner. It knows common secret formats, but only the names of
people and projects that you list in `private_names`. It cannot prove that you read the text, so read it
before you approve. A refused
draft stays in `~/.agents/lessons/drafts/`.

## The daily review

Once a day, the first new session starts a review in the background. It reads the open lessons
that you wrote, closes duplicates, and opens one pull request (PR) with the fixes. The PR lists one
decision for each lesson: fixed, duplicate, covered, declined or needs person. It never merges.

- **Cost:** it starts a paid Claude session only when there is a new lesson, or a new comment by
  you on an open one. A lesson that an open lessons PR already decided is left out.
- **Limits:** a review may change only `README.md`, `docs/`, and the plugin's commands and skills. It
  may not change its own scripts and config. The script refuses any other result before the commit.
- **Access:** it needs `git`, and `gh` signed in with push access to the repo. Without that access
  it does nothing.
- **Failures:** the next new session shows one line. A review that failed before its PR was open is
  tried again the next day. A duplicate that could not be closed is not: close it by hand.
- **Logs:** the daily run writes `~/.agents/lessons/<date>.log`. `/tol:lessons review` prints its
  result instead.

## Change the defaults

Set any of these in `~/.agents/config/tol/lessons.toml`. The scripts read `repo`, `label`, `confirm`
and `private_names` only from this file, so `confirm=off` on one call has no effect.

```toml
daily = false              # never start the daily review
confirm = "off"            # file lessons without asking you: nobody reads them before they are public
private_names = ["<name>"] # removed from every lesson
repo = "<you>/<your fork>" # file and review lessons in your own fork
```

🤖 Generated with stochastic optimism by clankers 🤖
