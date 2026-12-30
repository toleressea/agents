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
        root = self.tree(test_a="raise SystemExit(1)\n")
        with mock.patch.object(check, "HEAVY", {"plugins/test_a.py"}):
            self.assertEqual(check.tests(root), [])
            self.assertEqual(check.tests(root, heavy=True), ["plugins/test_a.py"])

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
