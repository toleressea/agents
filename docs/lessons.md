[Back to the README](../README.md)

# Lessons

The skills improve from use. When a run shows that a skill is wrong or wasteful, the skill
calls `/tol:lessons`, which drafts an issue labelled `lesson` for this repo. The repo is public, so
a script replaces secrets, email addresses and home folders, and shows you the exact text.

To approve the text, type `file <code>` with the code from the draft. The script looks for your
message in the session's transcript and refuses to file without it. It cannot find names of people
or projects, and it cannot prove that you read the text, so read it before you approve. A refused
draft stays in `~/.agents/lessons/drafts/`.

## The daily review

Once a day, the first new session starts a review in the background. It reads the open lessons
that you wrote, closes duplicates, and opens one pull request (PR) with the fixes. The PR lists one
decision for each lesson: fixed, duplicate, covered, declined or needs person. It never merges.

- **Cost:** it starts a paid Claude session only when there is a new lesson, or a new comment by
  you on an open one, and no lessons PR is open.
- **Limits:** a review may change only `README.md`, `docs/`, and the plugin's commands and skills. It
  may not change its own scripts and config. The script refuses any other result before the commit.
- **Access:** it needs `git`, and `gh` signed in with push access to the repo. Without that access
  it does nothing.
- **Failures:** the next new session shows one line. The review is tried again the next day.
- **Logs:** they are in `~/.agents/lessons/`.

## Change the defaults

Set any of these in `~/.agents/config/tol/lessons.toml`:

```toml
daily = false              # never start the daily review
confirm = "off"            # file lessons without asking you
repo = "<you>/<your fork>" # file and review lessons in your own fork
```

🤖 Generated with stochastic optimism by clankers 🤖
