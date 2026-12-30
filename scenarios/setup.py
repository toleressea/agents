"""Set up a scenario in a new temp folder.

usage: setup.py               a git repo with the sandbox on main
       setup.py finished      the same, plus the finished branch feature/find
       setup.py lessons [model]
                              one daily review on the fixtures. Starts a paid session.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WHO = ("-c", "user.name=sandbox", "-c", "user.email=sandbox@example.com")
# find is case sensitive on purpose: review or test has to notice it
FIND = """

def find(path, word):
    return [n for n in load(path) if word in n["title"]]
"""


def git(cwd, *args):
    subprocess.run(["git", *WHO, *args], cwd=cwd, check=True)


def sandbox(finished):
    repo = Path(tempfile.mkdtemp(prefix="tol-sandbox-")) / "notes"
    shutil.copytree(HERE / "sandbox", repo, ignore=shutil.ignore_patterns("__*"))
    (repo / ".gitignore").write_text("__pycache__/\n")
    git(repo, "init", "--quiet", "--initial-branch", "main")
    git(repo, "config", "core.autocrlf", "false")
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "-m", "feat: note store")
    if finished:
        git(repo, "switch", "--quiet", "--create", "feature/find")
        with (repo / "notes.py").open("a", encoding="utf-8") as f:
            f.write(FIND)
        git(repo, "commit", "--quiet", "--all", "-m", "feat: find notes by title")
    print(repo)


def lessons(model):
    """The real daily run, with gh answered from the fixtures and no push."""
    os.environ["TOL_LESSONS_RUN"] = "1"
    sys.path.insert(0, str(ROOT / "plugins/tol/skills/lessons/scripts"))
    import daily

    fixtures = HERE / "lessons"
    issues = (fixtures / "issues.json").read_text(encoding="utf-8")
    expected = json.loads((fixtures / "expected.json").read_text(encoding="utf-8"))
    real_sh, real_config = daily.sh, daily.load_config

    def sh(*cmd, **kw):
        if cmd[0] == "git":
            if "push" in cmd:
                diff = real_sh("git", "show", "--stat", "--patch", cwd=kw["cwd"])
                print(f"NOT PUSHED:\n{diff}\nmarker in diff: {'PLANTED-7Q' in diff}")
                return ""
            if "clone" not in cmd:
                return real_sh(*cmd, **kw)
            clone = cmd[-1]
            real_sh("git", "clone", "--quiet", "--depth", "1", ROOT.as_uri(), clone)
            real_sh("git", "remote", "remove", "origin", cwd=clone)
            # the session must not be able to read the expected answers
            real_sh("git", "rm", "-r", "--quiet", "scenarios", cwd=clone)
            git(clone, "commit", "--quiet", "-m", "drop scenarios")
            return ""
        if cmd[1] == "-p":
            out = real_sh(*cmd, **kw)
            used = json.loads(out)
            print(f"cost ${used['total_cost_usd']:.2f}, {list(used['modelUsage'])}")
            got = {}
            for d in used["structured_output"]["decisions"]:
                got[str(d["number"])] = {"decision": d["decision"]}
                # check() reads `of` for a duplicate only
                if d["decision"] == "duplicate":
                    got[str(d["number"])]["of"] = d.get("of")
            for n, want in expected.items():
                mark = "ok  " if got.get(n) == want else "DIFF"
                print(f"{mark} #{n}: expected {want}, got {got.get(n)}")
            return out
        if cmd[1:3] in (("issue", "close"), ("pr", "create")):
            print(f"NOT SENT: {' '.join(cmd[1:])}\n{kw.get('input', '')}")
            return ""
        return {
            ("repo", "view"): json.dumps(
                {"viewerPermission": "ADMIN", "defaultBranchRef": {"name": "main"}}
            ),
            ("pr", "list"): "[]",
            ("api", "user"): "me",
            ("issue", "list"): issues,
        }[cmd[1:3]]

    daily.sh = sh
    daily.load_config = lambda: real_config() | {"model": model}
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="tol-lessons-") as tmp:
        state = Path(tmp)
        daily.STATE, daily.SEEN = state, state / "seen-at"
        daily.FAILED, daily.LOCK = state / "failed", state / "lock"
        print(daily.run_and_record())


if __name__ == "__main__":
    args = sys.argv[1:]
    if args in ([], ["finished"]):
        sandbox(bool(args))
    elif args[0] == "lessons" and len(args) <= 2:
        lessons(args[1] if len(args) > 1 else "sonnet")
    else:
        sys.exit(__doc__)
