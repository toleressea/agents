import contextlib
import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import check

PASSING = "def test_a():\n    assert True\n"


class CheckTest(unittest.TestCase):
    def tree(self, **files):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        folder = Path(d.name) / "plugins"
        folder.mkdir()
        for name, text in files.items():
            (folder / f"{name}.py").write_text(text)
        return Path(d.name)

    def test_both_kinds_pass_with_proof(self):
        root = self.tree(test_a=PASSING, test_b="print('ok')\n")
        self.assertEqual(check.tests(root), [])

    def test_a_file_without_a_run_test_fails(self):
        root = self.tree(
            test_empty="",
            test_silent="X = 1\n",
            test_no_methods="import unittest\n\n\nclass A(unittest.TestCase):\n    pass\n",
            test_skipped="import pytest\n\n\ndef test_a():\n    pytest.skip('no')\n",
        )
        self.assertEqual(len(check.tests(root)), 4)

    def test_a_failing_test_fails(self):
        root = self.tree(
            test_a="def test_a():\n    assert False\n",
            test_b="print('ok')\nraise SystemExit(1)\n",
        )
        self.assertEqual(len(check.tests(root)), 2)

    def test_heavy_files_run_only_with_all(self):
        root = self.tree(test_a="raise SystemExit(1)\n", test_b=PASSING)
        with mock.patch.object(check, "HEAVY", {"plugins/test_a.py"}):
            self.assertEqual(check.tests(root), [])
            self.assertEqual(check.tests(root, heavy=True), ["plugins/test_a.py"])

    def output(self, function, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            return function(*args), out.getvalue()

    def test_nothing_to_run_fails(self):
        self.assertEqual(check.tests(self.tree()), ["no test ran"])
        root = self.tree(test_a=PASSING)
        with mock.patch.object(check, "HEAVY", {"plugins/test_a.py"}):
            self.assertEqual(check.tests(root), ["no test ran"])

    def test_a_nested_file_is_found(self):
        root = self.tree()
        folder = root / "plugins" / "a" / "b"
        folder.mkdir(parents=True)
        (folder / "test_deep.py").write_text("def test_a():\n    assert False\n")
        self.assertEqual(check.tests(root), ["plugins/a/b/test_deep.py"])

    def test_skipped_tests_of_a_file_are_counted_in_its_line(self):
        skip = "import pytest\n\n\ndef test_b():\n    pytest.skip('no')\n"
        root = self.tree(test_a=skip + PASSING)
        self.assertIn("1 passed, 1 skipped", self.output(check.tests, root)[1])

    def test_main_reports_failures_and_skips(self):
        root = self.tree(test_a=PASSING, test_heavy="raise SystemExit(1)\n")
        clean = mock.patch.multiple(
            check,
            HEAVY={"plugins/test_heavy.py"},
            lint=lambda root: [],
            validate=lambda root: [],
        )
        with clean:
            code, out = self.output(check.main, [], root)
            self.assertEqual(code, 0)
            self.assertEqual(
                out.splitlines()[-1],
                "all checks passed (skipped: plugins/test_heavy.py)",
            )
            code, out = self.output(check.main, ["--all"], root)
            self.assertEqual(code, 1)
            self.assertEqual(out.splitlines()[-1], "FAILED: plugins/test_heavy.py")
            self.assertEqual(self.output(check.main, ["--al"], root)[0], 2)

    def test_a_lint_error_fails(self):
        root = self.tree(bad="import os\n")
        self.assertEqual(check.lint(root), ["ruff check"])

    def test_a_missing_tool_fails_only_in_ci(self):
        with mock.patch.object(check.shutil, "which", return_value=None):
            for ci, failed in (("", []), ("true", ["claude"])):
                with mock.patch.dict(os.environ, {"CI": ci}):
                    self.assertEqual(check.validate(Path(".")), failed)


if __name__ == "__main__":
    unittest.main()
