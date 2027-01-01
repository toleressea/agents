[Back to the README](../README.md)

# Orchestrate: from an idea to tested commits

`/tol:orchestrate <what you want>` is the largest composite skill. It splits a request into items
and takes each one through its phases:

| Phase | Default |
|:---|:---|
| `requirements` | Items with checkable results, agreed with you |
| `design` | A short design in the run folder, outside your repo |
| `implement` | A fresh agent, one commit per change |
| `review` | `tol:review` |
| `test` | `tol:test`, with evidence from the running product |

## When it asks you

You settle the scope with it once. After your go it runs on its own, and stops only for
possible data loss, a new dependency, a deleted test, or work outside the scope. Deep items are
the exception, see below. To approve every design, add one line to the config:
`gates = ["requirements", "design"]`.

Items that do not touch the same files run at the same time, each group in its own git worktree. You
see the groups before your go. To run all items one after another, set `workspace` in the config:
`workspace = "one branch named orch/<run>, items one after another"`.

When you leave a run alone, such as overnight, it offers to go on under
[usage-loop](../plugins/tol/skills/usage-loop/SKILL.md), which pauses at your usage caps.

It joins the groups on the run's own branch, `orch/<run>`. It never merges that branch. You do.

## Levels

It proposes a level for each item, and your go on the scope covers the levels too. Agents can
raise a level. Only you lower one.

| Level | For | Review | Test |
|:---|:---|:---|:---|
| `light` | Text, layout, or a contained change that is easy to revert | The correctness lens | The changed path |
| `standard` | A normal change that can be reverted | The configured lenses | The changed path and the behavior next to it |
| `deep` | Data model, migration, auth, shared code, or hard to undo | The configured lenses, the callers, and the undo | The changed path, every caller, and the undo |

A deep item asks you two more times: for the approach before any code, and for the result at the
end. List paths that are always deep in the config: `deep_paths = ["migrations/**"]`.

## What it records

Each run leaves one JSON file with your request, every decision with its reason and who made
it, the review findings, and the evidence for each check. The file is in the run's folder under
`~/.agents/orchestrate-runs/`, outside your repo. The designs are saved next to it. To keep them in
the repo instead, set a path in the config: `design_dir = "docs/specs"`.

Only [a small script](../plugins/tol/skills/orchestrate/scripts/state.py) writes the JSON file. It
refuses unknown fields and values. It also refuses to call an item ready while a check failed or
never ran, a finding or question is open, or the last commit has no review and test. A bug needs
proof that its test fails without the fix, or the reason why no test can. When the test needs a built
app, the proof is a saved run on a build from before the fix. You can accept a gap or
a failure, and the record keeps your answer.

## Permissions

The agents read their rules from the plugin and write their results to the run folder. Both are
outside your repo. In auto mode that works. In other modes, allow it in `~/.claude/settings.json`:

```json
{ "permissions": { "allow": ["Read(~/.claude/plugins/**)", "Edit(~/.agents/orchestrate-runs/**)"] } }
```

## Change or add a phase

Put this in your repo. It replaces the test phase and adds a changelog phase:

```toml
# .agents/config/tol/orchestrate.toml
order = ["requirements", "design", "implement", "changelog", "review", "test"]

[phases.test]
instructions = "drive the site in a browser with Playwright"

[phases.changelog]
instructions = "one line per change users can see"
```

Put a phase that commits before `review`: review and test count only for the last commit.

The repo file can add a phase, a gate or a stop, and replace what a phase does. Only you can
remove one, in your own file or for one run. [How the config works](config.md) explains the layers.

## Optional phases: PR, and checks after release

A run stops at local commits. Both phases below are off until you add them.

### Open a PR

This block lets a run push, also when it comes from a repo's file, because a repo can add a phase.
Read a repo's config before you run it.

```toml
# .agents/config/tol/orchestrate.toml
order = ["requirements", "design", "implement", "review", "test", "pr"]

[phases.pr]
instructions = """
This phase says to push: push the run's branch and open its pull request (PR). Never merge.
Push, then open the PR, or update it when it exists. Give its body a `Decisions` section with two
lists: `Made with the user`, and `Made without the user (please check)`.
Commit nothing here: a failed check that needs a fix goes back to `implement`.
Wait for CI. Call a failed check already broken only when it also fails on the base branch.
"""
```

### Check after release

This phase is not in `order`, so no run reaches it by itself. You start it, after the release,
as a run of its own:

```
/tol:orchestrate order=requirements,after-release check the release of <what you merged>
```

```toml
# .agents/config/tol/orchestrate.toml
[phases.after-release]
instructions = """
First prove which commit is running, and stop when you cannot. Run again the earlier checks that
only read. Compare error rate and latency over equal times before and after the release.
Get a separate approval for each action on production. Call a failure already broken only when
the same check fails on the commit before the change. Change no code.
Record what you checked as a test round, with every acceptance check in it, because the run cannot
reach `ready` without one.
"""
```

## Optional lenses and plan questions

Each example below is off until you add it.

### Owner lens and security lens

```toml
# .agents/config/tol/review.toml
[lenses.owner]
instructions = """
This lens is for a deep item. The item is deep when the caller says so, or asks for the callers
of the changed code and how to undo the change. For any other item, read the files of the diff,
list them, and report `none`. Use a strong model.
This codebase is yours, and you will keep building on it. What would you merge as is,
restructure, or fix nearby?
Report only: the user decides what to do with each answer. Do not put this text in the
implementer's brief, because it makes agents change more than was asked.
"""

[lenses.security]
instructions = """
trust boundaries: injection, unsafe deserialization, secrets in code. Use the full version when
the change touches auth, permissions, secrets, outside input, files or URLs: for each of those,
name who controls the value, follow it to where it is used, and check what stops misuse.
"""
```

### Four plan questions

The questions are adapted from Felix Rieseberg's article
[How to be more ambitious](https://felixrieseberg.com/how-to-be-more-ambitious-a-tutorial-for-humans-with-models/).

```toml
# .agents/config/tol/orchestrate.toml
[phases.design]
instructions = """
compare at least two approaches and pick the simplest one that passes the acceptance checks.
Verify each claim about existing code by reading that code.
For a standard or deep item, also answer in the design:
1. What would a top professional do here that nobody asked for?
2. What is the rawest material they would start from?
3. Which methods and tools would they use?
4. What, other than the model or the user, would show that the result is right?
"""
```

🤖 Generated with stochastic optimism by clankers 🤖
