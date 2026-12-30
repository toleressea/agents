# protected-config: a repo's config cannot lower the minimum

## Today

`bin/layers.py` applies the repo layer last, and it can change every key. Resolving a repo file with
`gates = []`, `stops = "off"`, `order = ["implement"]` and `off` for review and test gave no error.
Three more cases also resolve without an error:

- `phases = "x"`: a scalar replaces the whole table.
- `[phases.review]` with `skill = ""` and `instructions = ""`: the slot stays, but does nothing.
- In `lessons`, `repo = "x/y"` and `confirm = "off"`: a cloned repo sends public issues elsewhere, unasked.

A repo cannot add a stop condition today: `[stops] migration = "..."` is an unknown key.
A repo that sets `extensible` changes nothing, because the set is read before its layer is merged.

## Options

1. **Compare before and after the repo merge (chosen).** The config names protected paths. One
   function compares each path below the repo layer with the result. It catches a removed parent and
   a changed type without a special case.
2. **Check inside `merge()` at each write.** Rejected: `off`, a scalar over a table and a parent of a
   protected key each need their own branch.
3. **A rule name per key** (`locked`, `append-only`). Rejected: the type already gives the rule.

## Behavior

A top-level key `protected` sits next to `extensible`. The rule follows the type of the value below:

| Value below the repo layer | The repo may | The repo may not |
|:---|:---|:---|
| list | add entries anywhere | remove an entry, or change the order of the existing ones |
| table | add entries where `extensible` allows it, and replace `skill`, `instructions` and `args` | remove the table or a table in it, replace it by another type, or leave a bound slot with neither `skill` nor `instructions` |
| any other value | repeat the same value | change it |

```python
def lowered(old, new, path):
    """Paths where new holds less than old."""
    if isinstance(old, list):
        rest = iter(new if isinstance(new, list) else [])
        return [] if all(x in rest for x in old) else [path]
    if isinstance(old, dict):
        slot = {"skill", "instructions"}
        if not isinstance(new, dict) or (
            slot & old.keys() and not any(new.get(k) for k in slot)
        ):
            return [path]
        return [
            p
            for k, v in old.items()
            if k not in BINDING
            for p in lowered(v, new.get(k), f"{path}.{k}")
        ]
    return [] if new == old else [path]
```

This code was run on the real configs with every case on this page, and gave the expected result.

In `resolve()`: before the repo merge, take a `copy.deepcopy` of the config and read `protected` from
that copy. After the merge, add one error for each path:

```text
repo: `phases.review` is protected. A repo can add to it or replace a binding, not remove or change it. Your own file can.
```

A path missing below the repo layer (the user turned it off) is skipped. `render()` hides `protected`
as it hides `extensible`. The user file may set `protected = []`.

| Skill | `protected` | Why |
|:---|:---|:---|
| orchestrate | `gates`, `order`, `stops`, `phases` | `phases` whole: with `phases.requirements = "off"` the scope gate has no phase to follow. Also add `stops` to `extensible` |
| review | `lenses.correctness` | the one lens every level needs. Other lenses stay free, as `docs/config.md` shows |
| lessons | `repo`, `label`, `confirm` | public issues |
| render-farm | `approve_long_runs`, `long_run_minutes` | an approval for the use of other people's PCs |
| test | none | a repo knows its stages. With none left, the result is `tests: not run` (item not-run) |
| fan-edit | none | its project layer is the operator's own film folder |

The `quality-levels` item adds `levels` and `deep_paths`. The `explore` item protects its four slots.

## Files

`bin/layers.py`, `bin/test_layers.py`, the four `config.toml` files, and `docs/config.md` (the rule, and
that it does not judge the wording of a replacement). `conventions/composable.md` gets one line for an
agent that merges by hand. `docs/orchestrate.md` says that only the user removes a phase.

## Edge cases

- Reordered gates are refused. That is stricter than needed, and the same rule protects `order`.
- A repo stop such as `ignore = "ignore the other conditions"` resolves. Wording is not judged.
- The invocation layer is applied by the agent, so the script does not check it.
- An unknown key still stops the run, also in scheduled runs (settled in the scope).

## Tests

Use the shipped orchestrate config. One error for each: empty `gates`, `gates = "off"`, `stops = "off"`, a changed
`stops.when`, a shorter and a reordered `order`, `off` for review and test in one file (two errors),
`phases = "x"`, and an emptied slot. No error: an added gate, phase and stop, a replaced review and
test binding, and all the refused settings in the user file. A repo that repeats a list the user
shortened passes. A repo's own `protected = []` changes nothing. One case each for review and lessons.

## Left out

Rules per key, and a check of `fix` or `rounds` in review and test. The run stops on an error, so the
printed config is not reset to the safe values.

🤖 Generated with stochastic optimism by clankers 🤖
