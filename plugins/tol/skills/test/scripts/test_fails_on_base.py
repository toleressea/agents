import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("fails_on_base.py")
PY = sys.executable
TEST = "from calc import add\nassert add(2, 2) == 4, 'wrong sum'\n"


class FailsOnBaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.repo = root / "my repo"
        self.temp = root / "temp"
        self.repo.mkdir()
        self.temp.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env |= {
            "TMP": str(self.temp),
            "TEMP": str(self.temp),
            "TMPDIR": str(self.temp),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")
        self.write("calc.py", "def add(a, b):\n    return a - b\n")
        self.write("old test.py", "raise SystemExit('old test ran')\n")
        self.commit()
        self.write("calc.py", "def add(a, b):\n    return a + b\n")
        self.write("new test.py", TEST)
        self.commit()
        # work in progress of the user, staged and not staged
        self.write("staged.txt", "a")
        self.git("add", "staged.txt")
        self.write("loose.txt", "b")
        self.before = self.state()

    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.repo,
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self):
        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", "x")

    def state(self):
        return [
            self.git("rev-parse", "HEAD"),
            self.git("status", "--porcelain", "--branch"),
            self.git("branch", "--all"),
            self.git("worktree", "list"),
            self.git("ls-files", "--stage"),
        ]

    def prove(self, *args, cwd=None, env=None):
        r = subprocess.run(
            [PY, SCRIPT, *args],
            check=False,
            cwd=cwd or self.repo,
            env=self.env | (env or {}),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assert_clean()
        return r.returncode, r.stdout + r.stderr

    def assert_clean(self):
        self.assertEqual(self.state(), self.before)
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_fails_on_base(self):
        code, out = self.prove("HEAD~1", "new test.py", "--", PY, "new test.py")
        self.assertEqual(code, 0, out)
        self.assertIn("AssertionError: wrong sum", out)
        self.assertIn("exit code 1", out)
        self.assertIn("import error", out)

    def test_passes_on_base(self):
        code, out = self.prove("HEAD", "new test.py", "--", PY, "new test.py")
        self.assertEqual(code, 1, out)
        self.assertIn("PASSES ON BASE", out)

    def test_uncommitted_test_file_is_used(self):
        self.write("new test.py", TEST.replace("wrong sum", "edited"))
        self.before = self.state()
        code, out = self.prove("HEAD~1", "new test.py", "--", PY, "new test.py")
        self.assertEqual(code, 0, out)
        self.assertIn("edited", out)

    def test_could_not_run(self):
        ok = ["--", PY, "new test.py"]
        for args, message in (
            (["nope", "new test.py", *ok], "nope is not a commit"),
            (["HEAD~1", "missing.py", *ok], "missing.py is not in the checkout"),
            (["HEAD~1", str(SCRIPT), *ok], "outside the repo"),
            (["HEAD~1", ".", *ok], "is a folder"),
            (["HEAD~1", "new test.py", "--", "no-such-tool"], "command not found"),
            (["HEAD~1", "new test.py"], "after --"),
            (["HEAD~1", "new test.py", "--"], "after --"),
        ):
            code, out = self.prove(*args)
            self.assertEqual(code, 2, out)
            self.assertIn(message, out)

    def test_outside_a_repo(self):
        code, out = self.prove("HEAD", "x", "--", PY, cwd=self.temp.parent)
        self.assertEqual(code, 2, out)

    def test_renamed_and_deleted_files(self):
        self.git("mv", "old test.py", "renamed.py")
        self.before = self.state()
        show = "import os; raise SystemExit(' '.join(sorted(os.listdir())))"
        code, out = self.prove(
            "HEAD~1", "old test.py", "renamed.py", "--", PY, "-c", show
        )
        self.assertEqual(code, 0, out)
        self.assertIn("calc.py renamed.py\n", out)
        code, out = self.prove("HEAD~1", "old test.py", "--", PY, "-c", show)
        self.assertEqual(code, 2, out)
        self.assertIn("none of the test files", out)

    def test_runs_in_the_same_subfolder(self):
        self.write("sub dir/test_a.py", "raise SystemExit('ran in sub')\n")
        self.before = self.state()
        code, out = self.prove(
            "HEAD~1", "test_a.py", "--", PY, "test_a.py", cwd=self.repo / "sub dir"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("ran in sub", out)

    def test_hook_and_git_variables_cannot_reach_the_checkout(self):
        hook = self.repo / ".git" / "hooks" / "post-checkout"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f'#!/bin/sh\ntouch "{(self.repo / "hooked").as_posix()}"\n')
        hook.chmod(0o755)
        code, out = self.prove(
            "HEAD~1",
            "new test.py",
            "--",
            PY,
            "-c",
            "import os; raise SystemExit(5 if os.system('git rm --quiet calc.py') == 0 else 6)",
            env={
                "GIT_DIR": str(self.repo / ".git"),
                "GIT_WORK_TREE": str(self.repo),
                "GIT_INDEX_FILE": str(self.repo / ".git" / "index"),
            },
        )
        self.assertEqual(code, 0, out)
        self.assertIn("exit code 5", out)
        self.assertFalse((self.repo / "hooked").exists())

    def test_read_only_files_are_removed(self):
        lock = "import os,stat; os.mkdir('d'); open('d/f','w').close(); os.chmod('d/f',stat.S_IREAD); os.chmod('d',0o500); raise SystemExit(3)"
        code, out = self.prove("HEAD~1", "new test.py", "--", PY, "-c", lock)
        self.assertEqual(code, 0, out)
        self.assertIn("exit code 3", out)

    def test_file_still_open_after_the_command(self):
        hold = "import time; f = open('held', 'w'); time.sleep(2)"
        start = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {hold!r}]); raise SystemExit(1)"
        code, out = self.prove("HEAD~1", "new test.py", "--", PY, "-c", start)
        self.assertEqual(code, 0, out)

    def test_timeout_stops_the_command_and_its_children(self):
        child = "import time; f = open('held', 'w'); time.sleep(50)"
        start = (
            f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
        )
        began = time.monotonic()
        code, out = self.prove(
            "--timeout", "2", "HEAD~1", "new test.py", "--", PY, "-c", start
        )
        self.assertEqual(code, 2, out)
        self.assertIn("stopped after 2 seconds", out)
        self.assertLess(time.monotonic() - began, 30)

    def test_interrupt_removes_the_worktree(self):
        flags = {}
        stop = signal.SIGINT
        if os.name == "nt":
            # a Ctrl+C event would also reach the test runner
            flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            stop = signal.CTRL_BREAK_EVENT
        process = subprocess.Popen(
            [PY, SCRIPT, "HEAD~1", "new test.py", "--"]
            + [PY, "-c", "import time; open('started', 'w'); time.sleep(50)"],
            cwd=self.repo,
            env=self.env,
            stdout=subprocess.PIPE,
            text=True,
            **flags,
        )
        deadline = time.monotonic() + 30
        while not list(self.temp.glob("*/tree/started")):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        process.send_signal(stop)
        out = process.communicate(timeout=30)[0]
        self.assertEqual(process.returncode, 2, out)
        self.assertIn("interrupted", out)
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
