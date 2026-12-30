"""Run new or changed tests against the base commit, to prove they can fail.

usage: fails_on_base.py [--timeout SECONDS] <base commit> <test file>... -- <command> [<argument>...]

Makes a temporary detached worktree at the base commit, copies only the given files into
it, runs the command there in the same subfolder as the current one, prints the end of the
output and the exit code, and removes the worktree. A given file that no longer exists in
the checkout is removed from the worktree too, so list both names of a renamed file.

Exit codes: 0 the command fails on base, 1 it passes on base, 2 it could not run.
It cannot tell an import error from the bug: read the output.
"""

import argparse
import collections
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

FAILS, PASSES, NO_RUN = 0, 1, 2
WINDOWS = os.name == "nt"


class CannotRun(Exception):
    pass


def git(*args, env=None, cwd=None):
    r = subprocess.run(
        ["git", *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=cwd,
    )
    if r.returncode:
        raise CannotRun(f"git {args[0]}: {r.stderr.strip()}")
    return r.stdout.strip()


def clean_env():
    """Without GIT_DIR, GIT_INDEX_FILE and so on, which point at the main checkout in a hook."""
    drop = set(git("rev-parse", "--local-env-vars").split())
    return {k: v for k, v in os.environ.items() if k not in drop}


def place(name, top, tree):
    """Copy one file from the checkout to the worktree, or remove it there. True when copied."""
    source = Path(name).absolute()
    source = source.parent.resolve() / source.name
    if not source.is_relative_to(top):
        raise CannotRun(f"{name} is outside the repo")
    if source.is_dir():
        raise CannotRun(f"{name} is a folder, name the files")
    target = tree / source.relative_to(top)
    # a folder link on base can lead out of the worktree
    if not target.parent.resolve().is_relative_to(tree):
        raise CannotRun(f"{name} is behind a link that leaves the worktree")
    existed = target.is_symlink() or target.exists()
    if not source.exists() and not existed:
        raise CannotRun(f"{name} is not in the checkout and not in the base commit")
    if existed:
        target.unlink()
    if not source.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return True


def find(program, cwd, env):
    """The program's full path. Windows needs it for npm.cmd and for relative paths."""
    if os.path.dirname(program):
        # an ignored tool such as .venv/bin/python exists only in the checkout
        for folder in (cwd, Path.cwd()):
            if found := shutil.which(str(folder / program)):
                return found
    elif found := shutil.which(program, path=env.get("PATH")):
        return found
    raise CannotRun(f"command not found: {program}")


def stop(process):
    """Stop the command and the processes it started."""
    if WINDOWS:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            check=False,
            capture_output=True,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def run(command, cwd, env, log, timeout):
    command = [find(command[0], cwd, env), *command[1:]]
    with open(log, "wb") as out:
        try:
            process = subprocess.Popen(
                command,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=not WINDOWS,
            )
        except OSError as e:
            raise CannotRun(f"cannot start {command[0]}: {e}") from e
        try:
            return process.wait(timeout)
        except subprocess.TimeoutExpired:
            stop(process)
            return None
        except BaseException:
            stop(process)
            raise


def remove(temp, tree, top, env):
    """Remove the worktree and its folder. Returns False when files are still in use."""

    def unlock(_func, path, _error):  # read-only files and folders
        try:
            os.chmod(os.path.dirname(path), 0o700)
            if not os.path.islink(path):
                os.chmod(path, 0o700)
        except OSError:
            pass

    handler = {"onexc" if sys.version_info >= (3, 12) else "onerror": unlock}
    for attempt in range(20):  # Windows keeps files locked for a moment
        shutil.rmtree(temp, **handler)
        if not temp.exists():
            break
        time.sleep(min(0.05 * attempt, 0.5))
    # not `git worktree prune`, which would also drop other worktrees that are offline
    if os.path.normcase(tree) in worktrees(top, env):
        git("worktree", "remove", "--force", "--force", str(tree), env=env, cwd=top)
    return not temp.exists()


def worktrees(top, env):
    lines = git("worktree", "list", "--porcelain", env=env, cwd=top).splitlines()
    return [os.path.normcase(Path(x[9:])) for x in lines if x.startswith("worktree ")]


def prove(base, files, command, timeout):
    env = clean_env()
    top = Path(git("rev-parse", "--show-toplevel", env=env)).resolve()
    try:
        ref = base + "^{commit}"
        sha = git("rev-parse", "--verify", "--end-of-options", ref, env=env)
    except CannotRun as e:
        raise CannotRun(f"{base} is not a commit") from e
    temp = Path(tempfile.mkdtemp(prefix="fails-on-base-")).resolve()
    tree = temp / "tree"
    log = temp / "output.txt"
    try:
        # an empty hooks folder: a post-checkout hook could change the main checkout
        (temp / "hooks").mkdir()
        hooks = f"core.hooksPath={temp / 'hooks'}"
        add = ("worktree", "add", "--quiet", "--detach", str(tree), sha)
        git("-c", hooks, *add, env=env, cwd=top)
        copied = [place(f, top, tree) for f in files]
        if not any(copied):
            raise CannotRun("none of the test files exists in the checkout")
        cwd = tree / Path.cwd().resolve().relative_to(top)
        if not cwd.is_dir():
            raise CannotRun("the current folder does not exist on base")
        code = run(command, cwd, env, log, timeout)
        with open(log, encoding="utf-8", errors="replace") as f:
            print("".join(collections.deque(f, maxlen=60)).rstrip())
    finally:
        for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), signal.SIG_IGN)
        if not remove(temp, tree, top, env):
            print(f"WARNING: files in use, delete this folder yourself: {temp}")
    print("---")
    if code is None:
        print(f"COULD NOT RUN: stopped after {timeout:g} seconds on base {sha[:12]}")
        return NO_RUN
    if code:
        print(f"FAILS ON BASE {sha[:12]}: exit code {code}")
        print("Read the output: an import error or a missing tool is not the bug.")
        return FAILS
    print(f"PASSES ON BASE {sha[:12]}: exit code 0")
    print(
        "These tests do not prove the fix. Check that tests ran, and that they load the "
        "code from their own folder, not from an installed copy of the checkout."
    )
    return PASSES


def interrupt(*_):
    raise KeyboardInterrupt


def main(argv):
    parser = argparse.ArgumentParser(
        usage="fails_on_base.py [--timeout SECONDS] <base> <test file>... -- <command>..."
    )
    parser.add_argument("--timeout", type=float, default=100)
    parser.add_argument("base")
    parser.add_argument("files", nargs="+")
    split = argv.index("--") if "--" in argv else len(argv)
    args, command = parser.parse_args(argv[:split]), argv[split + 1 :]
    if not command:
        parser.error("give the test command after --")
    for name in ("SIGTERM", "SIGHUP", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), interrupt)
    try:
        return prove(args.base, args.files, command, args.timeout)
    except KeyboardInterrupt:
        print("COULD NOT RUN: interrupted")
    except Exception as e:  # noqa: BLE001  # a crash would exit 1, which means "passes"
        print(f"COULD NOT RUN: {e if isinstance(e, CannotRun) else repr(e)}")
    return NO_RUN


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
