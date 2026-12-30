"""Run every check of the repo, the same way here and in CI. usage: python3 scripts/check.py [--all]

--all adds the heavy film test. In CI (`CI` set) a missing tool is a failure, elsewhere a skip.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTEST = "pytest@9.2.0"
RUFF = "ruff@0.17.8"
# needs ffmpeg and several minutes. every other test file is found by its name
HEAVY = {"plugins/tol/skills/fan-edit/scripts/test_fanedit.py"}
PYTEST_STYLE = re.compile(
    r"^\s*(async def test_|def test_)|unittest\.TestCase", re.MULTILINE
)
# what did not run, repeated in the last line so a pass cannot hide it
SKIPPED = []


def skip(name, why):
    print(f"skip {name}: {why}")
    SKIPPED.append(name)


def run(name, argv, cwd, proof="", env=None):
    """Print one result line, and the output when it failed. True when it passed."""
    tool = shutil.which(argv[0])
    if not tool:
        why = f"{argv[0]} is not on PATH"
        if os.environ.get("CI"):
            print(f"FAIL {name}: {why}")
            return False
        skip(name, why)
        return True
    done = subprocess.run(
        [tool, *argv[1:]],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    found = re.search(proof, done.stdout, re.MULTILINE)
    if done.returncode == 0 and found:
        print(f"ok   {name}" + (f": {found[0]}" if proof else ""))
        return True
    why = f"exit {done.returncode}" if done.returncode else "no test ran"
    print(f"FAIL {name}: {why}\n{done.stdout[-4000:]}")
    return False


def tests(root, heavy=False):
    """Run each test file in its own folder and return the ones that failed."""
    failed, ran = [], 0
    for path in sorted(
        p for d in ("plugins", "scripts") for p in (root / d).rglob("test_*.py")
    ):
        name = path.relative_to(root).as_posix()
        if name in HEAVY and not heavy:
            skip(name, "heavy, runs with --all")
            continue
        if PYTEST_STYLE.search(path.read_text(encoding="utf-8")):
            argv = ["uvx", "--python", "3.12", PYTEST, "-q", "-p", "no:cacheprovider"]
            proof = r"\b[1-9]\d* passed\b.*"
        else:
            # a script has no runner to count its tests, so it must print `ok` itself
            argv = ["uv", "run", "--no-project", "--python", "3.12"]
            proof = r"^ok\b.*"
        before = len(SKIPPED)
        if not run(name, [*argv, path.name], path.parent, proof):
            failed.append(name)
        ran += len(SKIPPED) == before
    return failed if ran else [*failed, "no test ran"]


def lint(root):
    return [
        f"ruff {args[0]}"
        for args in (["check"], ["format", "--check"])
        if not run(f"ruff {args[0]}", ["uvx", RUFF, *args, "."], root)
    ]


def validate(root):
    # the plugin's hooks must not start a lessons run from here
    env = os.environ | {"TOL_LESSONS_RUN": "1"}
    argv = ["claude", "plugin", "validate", "plugins/tol"]
    return [] if run("claude plugin validate", argv, root, env=env) else ["claude"]


def main(argv, root=ROOT):
    SKIPPED.clear()
    if argv not in ([], ["--all"]):
        print(__doc__)
        return 2
    failed = lint(root) + validate(root) + tests(root, heavy=bool(argv))
    result = f"FAILED: {', '.join(failed)}" if failed else "all checks passed"
    print(f"\n{result}" + (f" (skipped: {', '.join(SKIPPED)})" if SKIPPED else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace", line_buffering=True)
    sys.exit(main(sys.argv[1:]))
