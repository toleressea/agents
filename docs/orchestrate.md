[Back to the README](../README.md)

# Orchestrate: from an idea to tested commits

`/tol:orchestrate <what you want>` is the largest composite skill. It splits a request into items
and takes each one through its phases:

| Phase | Default |
|:---|:---|
| `requirements` | Items with checkable results, agreed with you |
| `design` | A short design in the repo |
| `implement` | A fresh agent, one commit per change |
| `review` | `tol:review` |
| `test` | `tol:test`, with evidence from the running product |

## When it asks you

You settle the scope with it once. After your go it runs on its own, and stops only for
possible data loss, a new dependency, a deleted test, or work outside the scope. Deep items are
the exception, see below. To approve every design, add one line to the config:
`gates = ["requirements", "design"]`.

It never merges. You do.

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
it, the review findings, and the evidence for each check. The files are in
`~/.agents/orchestrate-runs/`, outside your repo.

Only [a small script](../plugins/tol/skills/orchestrate/scripts/state.py) writes the file. It
refuses unknown fields and values. It also refuses to call an item ready while a check failed or
never ran, a finding or question is open, or the last commit has no review and test. A bug needs
proof that its test fails without the fix, or the reason why no test can. You can accept a gap or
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
order = ["requirements", "design", "implement", "review", "test", "changelog"]

[phases.test]
instructions = "drive the site in a browser with Playwright"

[phases.changelog]
instructions = "one line per change users can see"
```

The repo file can add a phase, a gate or a stop, and replace what a phase does. Only you can
remove one, in your own file or for one run. [How the config works](config.md) explains the layers.

🤖 Generated with stochastic optimism by clankers 🤖
