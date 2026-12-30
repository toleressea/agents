[Back to the README](../README.md)

# How the config works

## The problem

Every team tests and reviews differently. A frontend team drives a browser. A pipeline team
replays data. With ordinary skills you get one of two results: each team copies the skill and
the copies drift apart, or one skill grows a branch for every team.

## The idea

A **composite** skill owns an outcome and a list of named steps. It does not know how a step
is done. Config binds each step to another skill, to plain instructions, or to both.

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

The first repo adds a lens. The second adds another one and turns the `docs` lens off.

## Where settings come from

Each layer changes the one before it:

1. The defaults that ship with the skill.
2. `~/.agents/config/tol/<skill>.toml`, for you.
3. `.agents/config/tol/<skill>.toml`, for the repo.
4. `key=value` after the command, for one run.

Two parts skip the repo layer. The daily run of `lessons` ignores it, and `render-farm` takes its
list of PCs only from your own file.

## What a repo cannot lower

A skill can list settings under `protected`. The repo file may add to them and replace a
`skill`, `instructions` or `args` binding. It may not remove an entry, a phase, a lens or a stop,
change a value, reorder a list or leave a slot empty. The run stops with a `CONFIG ERROR`. Your
own file and `key=value` can change all of them. A list in the repo file replaces the list below
it, so it has to repeat the entries of your own file too.

| Skill | Protected in the repo file |
|:---|:---|
| `orchestrate` | `gates`, `order`, `stops`, `phases`, `levels`, `deep_paths` |
| `review` | `lenses.correctness`, `fix` |
| `test` | `fix` |
| `explore` | `target`, `explore`, `verify`, `triage` |
| `lessons` | `repo`, `label`, `confirm`, `private_names` |
| `render-farm` | `approve_long_runs`, `long_run_minutes`, `workers` |

The check does not judge the wording of a replacement. A repo can bind a phase to instructions
that do very little, so read the printed config of a repo you do not trust.

## Check your settings

`/tol:orchestrate dry-run` prints every setting and the layer it came from. It works for every
composite skill.

An unknown key or a missing skill stops the run. So does a key with any character other than
letters, digits, `_` and `-`. It never falls back to a default without
telling you.

## Block the stash and .env reads

A hook can stop two mistakes before they happen: `git stash`, which every worktree of a clone
shares, and a direct read of a `.env` file. It is off until your own file turns it on:

```toml
# ~/.agents/config/tol/command-guard.toml
enabled = true
```

A repo cannot turn it on or off. It checks the Bash, PowerShell and Read tools. Templates such
as `.env.example` can be read, and so can a command that only passes the file on
(`--env-file .env`, `source .env`). It needs `python3` 3.11 or newer.

**Cost when off:** `python3` starts only for a command whose text holds `stash` or `.env`, for
`cat` with a redirect or a heredoc, and for a Read of a `.env` file. Claude Code can also start it
for a command that it cannot split into parts, or that uses variables. Each start took 0.1 to
0.3 seconds on the Windows PC it was measured on. Other calls start nothing.

**What it does not catch:**

- The Grep tool, because a hook cannot be limited to the files that a search reads.
- Search commands such as `grep`, `rg` and `Select-String`. Their pattern is often the text
  `.env`, and a wrong block is worse than a miss.
- A redirect into a command other than `cat`, such as `head < .env`.
- Anything on purpose: a script, a git alias or a variable gets past it.

## The composite skills

Each file lists the settings and their defaults:

- [orchestrate](../plugins/tol/skills/orchestrate/config.toml)
- [review](../plugins/tol/skills/review/config.toml)
- [test](../plugins/tol/skills/test/config.toml)
- [explore](../plugins/tol/skills/explore/config.toml)
- [lessons](../plugins/tol/skills/lessons/config.toml)
- [fan-edit](../plugins/tol/skills/fan-edit/config.toml)
- [render-farm](../plugins/tol/skills/render-farm/config.toml)

The full rules are in [composable.md](../plugins/tol/conventions/composable.md). The merge is one
small script, [layers.py](../plugins/tol/bin/layers.py), with
[tests](../plugins/tol/bin/test_layers.py).

🤖 Generated with stochastic optimism by clankers 🤖
