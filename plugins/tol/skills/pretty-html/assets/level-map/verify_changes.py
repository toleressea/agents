# usage: verify_changes.py <before data.json> <changes.json> <after data.json>
# checks the after extract is the before extract with exactly the export's changes, and prints the mismatch count
import json
import sys
from pathlib import Path

TOL = 1e-3
before, changes, after = (
    json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:4]
)
bad = []


def same(a, b):
    return a == b if isinstance(a, bool) or isinstance(b, bool) else abs(a - b) <= TOL


def diff(want, got):
    return [
        f"{k} {want.get(k)} != {got.get(k)}"
        for k in want.keys() | got.keys()
        if k not in want or k not in got or not same(want[k], got[k])
    ]


after_levels = {l["name"]: l for l in after["levels"]}
for lb in before["levels"]:
    name = lb["name"]
    la = after_levels.pop(name, None)
    if la is None:
        bad.append(f"{name}: level missing after")
        continue
    ch = changes["levels"].get(name, {})
    want = {it["id"]: dict(it["values"]) for it in lb["items"]}
    for u in ch.get("update", []):
        for k, c in u["changes"].items():
            want[u["id"]][k] = c["to"]
    for d in ch.get("delete", []):
        want.pop(d["id"])
    got = {it["id"]: it for it in la["items"]}
    for id_, values in want.items():
        if id_ not in got:
            bad.append(f"{name}: gone {id_}")
            continue
        for m in diff(values, got.pop(id_)["values"]):
            bad.append(f"{name}: {id_}: {m}")
    # what is left in the after extract is new, and each new thing must be one add
    for a in ch.get("add", []):
        hit = next(
            (
                i
                for i, it in got.items()
                if it["kind"] == a["kind"]
                and it["shape"] == a["shape"]
                and not diff(
                    a["values"],
                    {k: it["values"][k] for k in a["values"] if k in it["values"]},
                )
            ),
            None,
        )
        if hit is None:
            bad.append(f"{name}: add not found {a}")
        else:
            got.pop(hit)
    for id_, it in got.items():
        bad.append(f"{name}: extra {it['kind']} {it['name']} {id_}")
bad += [f"{n}: level only after" for n in after_levels]
print("\n".join(bad))
print("mismatches", len(bad))
sys.exit(1 if bad else 0)
