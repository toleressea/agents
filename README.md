# agents

Agent skills with a fixed process and swappable steps. The skill owns the order of work and
the checks. Each team decides how a step is done, in a short config file, without copying
the skill.

They run in [Claude Code](https://code.claude.com/docs) as a plugin named `tol`.

## The problem

Every team tests and reviews differently. A frontend team drives a browser. A pipeline team
replays data. With ordinary skills you get one of two results: each team copies the skill and
the copies drift apart, or one skill grows a branch for every team.

## The idea

A **composite** skill owns an outcome and a list of named steps. It does not know how a step
is done. Config binds each step to another skill or to plain instructions.

`/tol:review` is the same skill in both of these repos:

```toml
# frontend repo: .agents/config/tol/review.toml
[lenses.accessibility]
instructions = "keyboard use, focus order, labels, contrast"
```

```toml
# data pipeline repo: .agents/config/tol/review.toml
[lenses.reruns]
instructions = "running the job twice gives the same rows, and a crash halfway loses nothing"
[lenses]
docs = "off"
```

## Orchestrate: from an idea to tested commits

`/tol:orchestrate <what you want>` is the largest composite. It splits a request into items
and takes each one through its phases:

| Phase | Default |
|---|---|
| `requirements` | Items with checkable results, agreed with you |
| `design` | A short design in the repo |
| `implement` | A fresh agent, one commit per change |
| `review` | `tol:review` |
| `test` | `tol:test`, with evidence from the running product |

You settle the scope with it once. After your go it runs on its own, and stops only for
possible data loss, a new dependency, a deleted test, or work outside the scope. To approve
designs too, add one line: `gates = ["requirements", "design"]`. It never merges. You do.

Each run leaves one JSON file with your request, every decision with its reason and who made
it, the review findings, and the evidence for each check.

Change a phase, or add one, in your repo:

```toml
# .agents/config/tol/orchestrate.toml
order = ["requirements", "design", "implement", "review", "test", "changelog"]

[phases.test]
instructions = "drive the site in a browser with Playwright"

[phases.changelog]
instructions = "one line per change users can see"
```

## How the config works

- **Layers.** Shipped defaults, then `~/.agents/config/tol/<skill>.toml` for you, then
  `.agents/config/tol/<skill>.toml` for the repo, then `key=value` for one run.
- **You can see it.** `/tol:orchestrate dry-run` prints every setting and the layer it came
  from.
- **It fails loudly.** An unknown key or a missing skill stops the run. It never falls back
  to a default without telling you.

The rules are in [composable.md](plugins/tol/conventions/composable.md), and the merge is one
small script, [layers.py](plugins/tol/bin/layers.py), with tests.

## Install

```
/plugin marketplace add toleressea/agents
/plugin install tol@toleressea
```

Update with `/plugin marketplace update toleressea`. The composite skills need Python 3.11 or
newer as `python3`. A skill that calls another `tol` skill needs the allow rule `Skill(tol:*)`
outside auto mode.

## Also in here

| Skill | What it does |
|---|---|
| `/tol:review` | Composite. Reviews a change through configurable lenses and verifies each finding. |
| `/tol:test` | Composite. Tests a change in stages: static, unit, integration, smoke, e2e. |
| `/tol:lessons <skill> <what happened>` | Composite. Records a lesson about a skill as a GitHub issue. The other skills call it, and [a daily review](#lessons) turns the issues into a PR. |
| `/tol:fan-edit <film> [what to change]` | Composite. Edits films you own: blur, black out, text cards, replaced clothes or objects, removed scenes. Copies everything else without encoding it again. Needs `uv` and `ffmpeg`. Read [its limits](plugins/tol/skills/fan-edit/SKILL.md#limits) first. |
| `/tol:render-farm` | Composite. Shares ComfyUI jobs between the GPUs of several PCs over SSH. Sets up a new helper PC with one command, tests its graphics card and measures its speed. |
| `/tol:watch-session` | Follows another Claude Code session live and checks its claims. |
| `/tol:usage-loop` | Runs a long job inside a usage budget you set. Pauses at a cap and writes a handoff so the work can resume. Works across your own accounts with `cswap`. |
| `/tol:model-routing` | Weekly refresh, from evidence, of which model and effort to use for which work. |
| `/tol:pretty-html` | Self-contained HTML reports, with notes, a sandbox for tuning games, and a balance matrix. |
| `/tol:unity-cli` | Drives a running Unity Editor from the terminal. Adds tested rules to Unity's own `unity-pipeline` skill, and reads your project's rules from `.agents/tol/unity-cli/README.md` ([example](plugins/tol/skills/unity-cli/examples/project-extension.md)). |
| `/tol:commit [all]` | One commit per discrete change. |
| `/tol:yt-transcript` | Pulls a YouTube transcript and answers questions about it. Needs `yt-dlp[default,curl-cffi]` and Node.js. |
| `/tol:yt-summary <url> [instructions]` | Turns a YouTube video into a one-page HTML summary with timestamp links. Uses `yt-transcript`, `pretty-html` and the `frontend-design` plugin skill. |
| `/tol:claude-artifacts` | Works with Claude Docs artifacts from Zed or another ACP host. |

| Command | What it does |
|---|---|
| `/tol:temp-log-add [marker]` | Adds temporary debug logs tagged with a marker. |
| `/tol:temp-log-remove [marker]` | Removes every log with that marker. |
| `/tol:normalize-audio <in> <out> [dB]` | Peak-normalizes audio files with ffmpeg. |

[global/CLAUDE.md](global/CLAUDE.md) is my own global agent file. A plugin cannot install one,
so I clone this repo on each device and make `~/.claude/CLAUDE.md` one line:
`@<path to clone>/global/CLAUDE.md`. It imports `~/.agents/model-routing.md`, which
`/tol:model-routing` creates.

## Lessons

The skills improve from use. When a run shows that a skill is wrong or wasteful, the skill
drafts an issue labelled `lesson` for this repo. You see the text before it is filed, because
the repo is public.

Once a day, the first new session starts a review in the background. It reads the open lessons
that you wrote, closes duplicates, and opens one PR with the fixes. It never merges. It starts
a paid Claude session only when there are new lessons and no lessons PR is open. It needs `git`,
and `gh` signed in with push access to the repo. Without that access it does nothing. Logs are in
`~/.agents/lessons/`.

Turn it off with `daily = false` in `~/.agents/config/tol/lessons.toml`, or set `repo` there to
your own fork.

## Develop

Load the working copy without installing: `claude --plugin-dir plugins/tol`.

🤖 Generated with stochastic optimism by clankers 🤖
