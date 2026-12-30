"""Run new or changed tests against the base commit, to prove they can fail.

usage: fails_on_base.py --expect TEXT [--timeout SECONDS] <base commit> <test file>... -- <command>...

Makes a temporary detached worktree at the base commit, copies only the given files into
it, runs the command there in the same subfolder as the current one, prints the end of the
output and the result, and removes the worktree. A given file that no longer exists in
the checkout is removed from the worktree too, so list both names of a renamed file.

TEXT is what only the bug's own failure prints, such as `assert 0 == 4`. Without it, a
missing import or a wrong path would look like the bug. A line of the test files that a
traceback repeats does not count.

Exit codes: 0 the command fails on base with TEXT in its output, 1 it passes on base,
2 it could not run, or it failed without TEXT.
"""

import argparse
import collections
import contextlib
import locale
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

FAILS, PASSES, NO_PROOF = 0, 1, 2
WINDOWS = os.name == "nt"
STOPS = ("SIGTERM", "SIGHUP", "SIGBREAK")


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
    # Windows also searches the current folder, which must not be the checkout
    with contextlib.chdir(cwd):
        if found := shutil.which(program, path=env.get("PATH")):
            return os.path.abspath(found)
    raise CannotRun(f"command not found: {program}. Not on base? Give the full path")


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


def clean_up(temp, tree, top, env):
    """Remove the worktree and its folder. Never raises, so the result is not lost."""
    for attempt in range(20):  # Windows keeps files locked for a moment
        with contextlib.suppress(RecursionError):  # Python 3.11, a locked file
            temp.cleanup()
        if not os.path.exists(temp.name):
            break
        time.sleep(min(0.05 * attempt, 0.5))
    try:
        if os.path.exists(temp.name):
            raise CannotRun("files are in use")
        # not `git worktree prune`, which would also drop other worktrees that are offline
        if os.path.normcase(tree) in worktrees(top, env):
            remove = ("worktree", "remove", "--force", "--force", str(tree))
            git(*remove, env=env, cwd=top)
    except CannotRun as e:
        folder = Path(temp.name).as_posix()
        delete = "import shutil, sys; shutil.rmtree(sys.argv[1], ignore_errors=True)"
        print(
            f"CLEANUP FAILED: {folder}: {e}. When nothing uses it, run: "
            f'python3 -c "{delete}" "{folder}" && git -C "{top.as_posix()}" '
            f'worktree remove --force --force "{tree.as_posix()}"'
        )


def worktrees(top, env):
    lines = git("worktree", "list", "--porcelain", env=env, cwd=top).splitlines()
    return [os.path.normcase(Path(x[9:])) for x in lines if x.startswith("worktree ")]


def decode(data):
    # on Windows many programs write the locale's encoding to a file
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(locale.getencoding(), errors="replace")


def lines(path):
    with open(path, "rb") as f:
        for line in f:
            yield decode(line).rstrip()


def bare(line):
    """The line without what test runners print before a source line: `>`, `E`, `12 |`."""
    return re.sub(r"^(?:\s|>|E\s|\d+\s*\|)+", "", line)


def report(code, log, expect, source, sha, timeout):
    """Print the end of the output and the result. Returns the exit code."""
    print("\n".join(collections.deque(lines(log), maxlen=60)).rstrip())
    # a traceback shows the test's source for any error, also before the real message
    matches = (x.strip() for x in lines(log) if expect in x and bare(x) not in source)
    found = collections.deque(matches, maxlen=1)
    print("---")
    if code is None:
        print(f"COULD NOT RUN: stopped after {timeout:g} seconds on base {sha[:12]}")
        return NO_PROOF
    if code == 0:
        print(f"PASSES ON BASE {sha[:12]}: exit code 0")
        print(
            "These tests do not prove the fix. Check that tests ran, and that they load the "
            "code from their own folder, not from an installed copy of the checkout."
        )
        return PASSES
    if not found:
        print(f"NOT PROVEN on base {sha[:12]}: exit code {code}, without {expect!r}")
        print("Read the output: is this the bug, or did the tests not run?")
        print("A line of the test files that a traceback repeats does not count.")
        return NO_PROOF
    print(f"FAILS ON BASE {sha[:12]}: exit code {code}")
    print(f"line: {found[0]}")
    return FAILS


def prove(base, files, command, expect, timeout):
    env = clean_env()
    top = Path(git("rev-parse", "--show-toplevel", env=env)).resolve()
    try:
        sha = git("rev-parse", "--verify", base + "^{commit}", env=env)
    except CannotRun as e:
        raise CannotRun(f"{base} is not a commit") from e
    temp = tempfile.TemporaryDirectory(
        prefix="fails-on-base-", ignore_cleanup_errors=True
    )
    tree = Path(temp.name).resolve() / "tree"
    try:
        # an empty hooks folder: a post-checkout hook could change the main checkout
        hooks = tree.with_name("hooks")
        hooks.mkdir()
        add = ("worktree", "add", "--quiet", "--detach", str(tree), sha)
        git("-c", f"core.hooksPath={hooks}", *add, env=env, cwd=top)
        copied = [place(f, top, tree) for f in files]
        if not any(copied):
            raise CannotRun("none of the test files exists in the checkout")
        cwd = tree / Path.cwd().resolve().relative_to(top)
        if not cwd.is_dir():
            raise CannotRun("the current folder does not exist on base")
        log = tree.with_name("output.txt")
        source = {bare(x) for f in files if Path(f).is_file() for x in lines(f)}
        code = run(command, cwd, env, log, timeout)
        # before the cleanup, which can fail or be killed
        return report(code, log, expect, source, sha, timeout)
    finally:
        for name in ("SIGINT", *STOPS):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), signal.SIG_IGN)
        clean_up(temp, tree, top, env)


def main(argv):
    parser = argparse.ArgumentParser(
        usage="fails_on_base.py --expect TEXT [--timeout SECONDS] <base> <test file>... "
        "-- <command>..."
    )
    parser.add_argument("--expect", required=True)
    parser.add_argument("--timeout", type=float, default=100)
    parser.add_argument("base")
    parser.add_argument("files", nargs="+")
    split = argv.index("--") if "--" in argv else len(argv)
    args, command = parser.parse_args(argv[:split]), argv[split + 1 :]
    if not command:
        parser.error("give the test command after --")
    if not args.expect.strip():
        parser.error("--expect needs text that the bug's failure prints")
    for name in STOPS:
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.default_int_handler)
    try:
        return prove(args.base, args.files, command, args.expect, args.timeout)
    except KeyboardInterrupt:
        print("COULD NOT RUN: interrupted")
    except Exception as e:  # noqa: BLE001  # a crash would exit 1, which means "passes"
        print(f"COULD NOT RUN: {e if isinstance(e, CannotRun) else repr(e)}")
    return NO_PROOF


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.exit(main(sys.argv[1:]))
