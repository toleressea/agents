[Back to the README](../README.md)

# Lessons

The skills improve from use. When a run shows that a skill is wrong or wasteful, the skill
calls `/tol:lessons`, which drafts an issue labelled `lesson` for this repo. You see the text
before it is filed, because the repo is public.

## The daily review

Once a day, the first new session starts a review in the background. It reads the open lessons
that you wrote, closes duplicates, and opens one pull request (PR) with the fixes. It never merges.

- **Cost:** it starts a paid Claude session only when there are new lessons and no lessons PR
  is open.
- **Access:** it needs `git`, and `gh` signed in with push access to the repo. Without that access
  it does nothing.
- **Logs:** they are in `~/.agents/lessons/`.

## Turn it off, or use your fork

Set one of these in `~/.agents/config/tol/lessons.toml`:

```toml
daily = false              # never start the daily review
repo = "<you>/<your fork>" # file and review lessons in your own fork
```

🤖 Generated with stochastic optimism by clankers 🤖
