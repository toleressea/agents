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
possible data loss, a new dependency, a deleted test, or work outside the scope. To approve
designs too, add one line to the config: `gates = ["requirements", "design"]`.

It never merges. You do.

## What it records

Each run leaves one JSON file with your request, every decision with its reason and who made
it, the review findings, and the evidence for each check. The files are in
`~/.agents/orchestrate-runs/`, outside your repo.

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
