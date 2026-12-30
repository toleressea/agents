# quality-levels: light, standard and deep items

## Options

1. **One table of three rows with plain text for review and test (chosen).** The orchestrator passes the
   text to the slot. No new keys in `review` or `test`.
2. **Structured keys per level** (`lenses = [...]`, `stages = [...]`). Rejected: it breaks when a repo adds a lens,
   and needs conditions in the config.
3. **Rules only in `SKILL.md`.** Rejected: the scope asks for a table in the config.

Passing text works today. The convention says that free text changes a key when it names the slot, so
"only the correctness lens" turns the other lenses off for that call.

## Config, in `skills/orchestrate/config.toml`

```toml
# glob patterns, relative to the repo root. An item that changes a match is deep.
deep_paths = []

# requirements proposes a level per item. Only the user lowers one.
[levels]
light = { when = "text, layout, or a contained change that is easy to revert", review = "only the correctness lens", test = "the changed path" }
standard = { when = "a normal change that can be reverted", review = "the configured lenses", test = "the changed path and the behavior next to it" }
deep = { when = "data model, migration, auth, shared code, or hard to undo", review = "the configured lenses, plus the callers of the changed code, and how to undo the change", test = "the changed path, every caller, and the undo" }
```

Add `levels` and `deep_paths` to `protected` (see protected-config). A repo can then add deep paths. It cannot
change a row, remove one, or remove the user's paths. The two approvals are not a key, because the scope fixes them.

## Behavior

1. **Requirements.** Propose a level with one line of reason, based on a number where possible: callers of the
   changed functions, or places that use the text. Judge what a change does with its feature flag on. When two
   levels fit, take the higher one. The user sees the levels with the scope, and the one approval covers them.
2. **Raise.** The orchestrator raises a level when the work shows a reason, for example a changed file that
   matches `deep_paths`. An agent asks for it in its report. Record the new `level_why`.
3. **Lower.** Only after an answer from the user. `state.py` refuses it without the question id.
4. **Review and test.** Pass the row's text with the slot's own instructions. When the user turned the correctness lens off, a
   light item uses the configured lenses.
5. **Every level** keeps lint, the tests, one review, and one check in the running product. A light item has fewer lenses and a
   smaller test target, not fewer stages.

**Deep items add two approvals.** All others keep the single scope approval.

| Approval | When | The user sees | Field |
|:---|:---|:---|:---|
| approach | after `design`, before `implement` | the design, its main rejected option, and how to undo it | `approved_approach` |
| result | after the last test round, before `ready` | the evidence for each acceptance check, the gaps by tier, and open risks | `approved_result` |

Both go through `state.py ask`. Other items keep moving. In a headless run the item stays in its phase, and
the run ends with the open question. An answer that is not a clear yes leaves the field empty.

## Fit with the other items

- **limited-rounds:** a fix gets only the correctness lens. A fix in a deep item gets the deep row again.
- **gap-tiers:** `accepted` closes one gap. It does not replace `approved_result`.
- **gates:** when a config adds `design` to `gates`, one answer serves as the gate and as `approved_approach`.
- **optional-lenses:** the plan questions apply to standard and deep items.

## Edge cases

- An item raised to deep during `implement` stops before the next code change, gets a design if it has none, and asks
  for the approach. Commits that exist stay on the branch.
- A deep item cannot skip `design`. A supplied spec that was checked against the code counts as the design.
- A commit after `approved_result` makes that answer old, and the script then refuses `ready`. Ask again.
- The user can set `level` in the request. "Quick" in a request is not a level.

## Files

`config.toml` and `SKILL.md` of orchestrate (about 10 lines), `docs/orchestrate.md` (the table and the two approvals), and
the level rules in `state.py`. The line in `docs/orchestrate.md` that says it asks once gets the exception for deep items.

## Tests

In `test_layers.py`: a repo adds a deep path without an error, and gets one for a changed row, `levels = "off"`, and a removed user path. A user file
may change all of them. In `test_state.py`: raise, refused lower, lower with an answered question, `implement` and `ready` without approval, and
a deep item with `design` skipped. The scenarios item runs one light and one deep item.

## Left out

A level for a whole run, a script that computes the level, a fourth level, and different models per level.

🤖 Generated with stochastic optimism by clankers 🤖
