import contextlib
import io
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fails_on_base

SCRIPT = Path(__file__).with_name("fails_on_base.py")
PY = sys.executable
TEST = "from calc import add\nassert add(2, 2) == 4, 'wrong sum'\n"


def link(target, path):
    """A folder link. Windows needs no rights for a junction."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(path))
    else:
        path.symlink_to(target)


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

    def prove(self, *args, cwd=None, env=None, expect="wrong sum"):
        r = subprocess.run(
            [PY, SCRIPT, "--expect", expect, *args],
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
        self.assertIn("exit code 1", out)
        self.assertTrue(out.endswith("\nline: AssertionError: wrong sum\n"), out)

    def test_a_failure_without_the_expected_text_is_not_proof(self):
        for command, shown in (
            ([PY, "tset.py"], "tset.py"),
            ([PY, "-c", "import calc, no_such_helper"], "no_such_helper"),
            ([PY, "-c", "print('Ran 0 tests'); raise SystemExit(5)"], "Ran 0 tests"),
        ):
            code, out = self.prove("HEAD~1", "new test.py", "--", *command)
            self.assertEqual(code, 2, out)
            self.assertIn("NOT PROVEN", out)
            self.assertIn(shown, out)

    def test_source_shown_by_a_traceback_is_not_proof(self):
        self.write(
            "new test.py",
            "import calc\n"
            "def test():\n"
            "    msg = 'wrong sum'\n"
            "    assert calc.nope(2, 2) == 4, 'wrong sum'\n"
            "test()\n",
        )
        self.before = self.state()
        pytest = (
            "    def test():\n"
            "        msg = 'wrong sum'\n"
            ">       assert calc.nope(2, 2) == 4, 'wrong sum'\n"
            "E       AttributeError: module 'calc' has no attribute 'nope'\n"
        )
        jest = "    > 4 |     assert calc.nope(2, 2) == 4, 'wrong sum'\n"
        for command in (
            ["new test.py"],
            ["-c", f"raise SystemExit({pytest!r})"],
            ["-c", f"raise SystemExit({jest!r})"],
        ):
            code, out = self.prove("HEAD~1", "new test.py", "--", PY, *command)
            self.assertEqual(code, 2, out)
            self.assertIn("NOT PROVEN", out)
        real = pytest + "E       AssertionError: wrong sum\n"
        code, out = self.prove(
            "HEAD~1", "new test.py", "--", PY, "-c", f"raise SystemExit({real!r})"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("line: E       AssertionError: wrong sum", out)

    def test_text_outside_ascii(self):
        self.write("new test.py", TEST.replace("wrong sum", "caf\\u00e9"))
        self.before = self.state()
        code, out = self.prove(
            "HEAD~1", "new test.py", "--", PY, "new test.py", expect="caf\u00e9"
        )
        self.assertEqual(code, 0, out)
        with mock.patch.object(
            fails_on_base.locale, "getencoding", return_value="cp1252"
        ):
            for data in ("caf\u00e9".encode(), "caf\u00e9".encode("cp1252")):
                self.assertEqual(fails_on_base.decode(data), "caf\u00e9")
            self.assertEqual(fails_on_base.decode(b"\x81"), "\ufffd")

    def test_expected_text_counts_only_with_a_failure(self):
        code, out = self.prove(
            "HEAD~1", "new test.py", "--", PY, "-c", "print('wrong sum')"
        )
        self.assertEqual(code, 1, out)

    def test_expected_text_is_found_above_the_printed_end(self):
        long = "print('wrong sum'); print('x\\n' * 500); raise SystemExit(1)"
        code, out = self.prove("HEAD~1", "new test.py", "--", PY, "-c", long)
        self.assertEqual(code, 0, out)
        self.assertIn("line: wrong sum", out)

    def test_passes_on_base(self):
        code, out = self.prove("HEAD", "new test.py", "--", PY, "new test.py")
        self.assertEqual(code, 1, out)
        self.assertIn("PASSES ON BASE", out)

    def test_uncommitted_test_file_is_used(self):
        self.write("new test.py", TEST.replace("wrong sum", "edited"))
        self.before = self.state()
        code, out = self.prove(
            "HEAD~1", "new test.py", "--", PY, "new test.py", expect="edited"
        )
        self.assertEqual(code, 0, out)

    def test_could_not_run(self):
        ok = ["--", PY, "new test.py"]
        for args, message in (
            (["nope", "new test.py", *ok], "nope is not a commit"),
            (["-1", "new test.py", *ok], "-1 is not a commit"),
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
        code, out = self.prove("HEAD~1", "new test.py", *ok, expect=" ")
        self.assertEqual(code, 2, out)
        self.assertIn("--expect", out)

    def test_a_tool_only_the_checkout_has_is_not_used(self):
        tool = self.repo / "tools" / ("tool.bat" if os.name == "nt" else "tool")
        self.write(f"tools/{tool.name}", "#!/bin/sh\n")
        shutil.copy2(tool, self.repo / tool.name)
        tool.chmod(0o755)
        self.before = self.state()
        for name in (f"tools/{tool.name}", tool.name):
            code, out = self.prove("HEAD~1", "new test.py", "--", name)
            self.assertEqual(code, 2, out)
            self.assertIn("command not found", out)
            self.assertIn("full path", out)
        code, out = self.prove("HEAD~1", "new test.py", "--", str(tool))
        self.assertNotIn("command not found", out)

    def test_folder_that_does_not_exist_on_base(self):
        (self.repo / "sub dir").mkdir()
        code, out = self.prove(
            "HEAD~1", "../new test.py", "--", PY, "-V", cwd=self.repo / "sub dir"
        )
        self.assertEqual(code, 2, out)
        self.assertIn("current folder does not exist on base", out)

    def test_file_behind_a_link_out_of_the_worktree(self):
        outside, tree = self.temp.parent / "outside", self.temp.parent / "tree"
        outside.mkdir()
        tree.mkdir()
        (outside / "test_a.py").write_text("keep")
        link(outside, tree / "linked")
        self.write("linked/test_a.py", "new")
        with self.assertRaisesRegex(fails_on_base.CannotRun, "leaves the worktree"):
            fails_on_base.place(self.repo / "linked/test_a.py", self.repo, tree)
        self.assertEqual((outside / "test_a.py").read_text(), "keep")

    def test_unexpected_crash_is_not_a_pass(self):
        with (
            mock.patch.object(fails_on_base, "prove", side_effect=RuntimeError("bang")),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            code = fails_on_base.main(["--expect", "x", "HEAD", "a", "--", "b"])
        self.assertEqual(code, 2)
        self.assertIn("bang", out.getvalue())

    def test_failed_cleanup_keeps_the_result(self):
        # autospec keeps the folder object alive, its finalizer would clean up
        out = io.StringIO()
        with (
            contextlib.chdir(self.repo),
            mock.patch.dict(os.environ, self.env),
            mock.patch.object(tempfile, "tempdir", str(self.temp)),
            mock.patch.object(tempfile.TemporaryDirectory, "cleanup", autospec=True),
            mock.patch.object(fails_on_base.time, "sleep"),
            mock.patch.object(fails_on_base.signal, "signal"),
            contextlib.redirect_stdout(out),
        ):
            args = ["--expect", "wrong sum", "HEAD~1", "new test.py"]
            code = fails_on_base.main([*args, "--", PY, "new test.py"])
        out = out.getvalue()
        self.assertEqual(code, 0, out)
        self.assertLess(out.index("FAILS ON BASE"), out.index("CLEANUP FAILED"))
        folder = next(self.temp.iterdir())
        self.assertIn(folder.as_posix(), out)
        command = out.split("run: ")[1].strip()
        subprocess.run(["sh", "-c", command], check=True, env=self.env)
        self.assert_clean()

    def test_outside_a_repo(self):
        code, out = self.prove("HEAD", "x", "--", PY, cwd=self.temp.parent)
        self.assertEqual(code, 2, out)

    def test_renamed_and_deleted_files(self):
        self.git("mv", "old test.py", "renamed.py")
        self.before = self.state()
        show = "import os; raise SystemExit(' '.join(sorted(os.listdir())))"
        code, out = self.prove(
            "HEAD~1",
            "old test.py",
            "renamed.py",
            "--",
            PY,
            "-c",
            show,
            expect="renamed.py",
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
            *("HEAD~1", "test_a.py", "--", PY, "test_a.py"),
            cwd=self.repo / "sub dir",
            expect="ran in sub",
        )
        self.assertEqual(code, 0, out)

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
            "import os; raise SystemExit('removed' if os.system('git rm --quiet calc.py') == 0 else 6)",
            env={
                "GIT_DIR": str(self.repo / ".git"),
                "GIT_WORK_TREE": str(self.repo),
                "GIT_INDEX_FILE": str(self.repo / ".git" / "index"),
            },
            expect="removed",
        )
        self.assertEqual(code, 0, out)
        self.assertFalse((self.repo / "hooked").exists())

    def test_read_only_files_are_removed(self):
        lock = "import os,stat; os.mkdir('d'); open('d/f','w').close(); os.chmod('d/f',stat.S_IREAD); os.chmod('d',0o500); raise SystemExit('made')"
        code, out = self.prove(
            "HEAD~1", "new test.py", "--", PY, "-c", lock, expect="made"
        )
        self.assertEqual(code, 0, out)

    def test_file_still_open_after_the_command(self):
        hold = "import time; f = open('held', 'w'); time.sleep(2)"
        start = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {hold!r}]); raise SystemExit('began')"
        code, out = self.prove(
            "HEAD~1", "new test.py", "--", PY, "-c", start, expect="began"
        )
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
            [PY, SCRIPT, "--expect", "x", "HEAD~1", "new test.py", "--"]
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
