import tempfile
import unittest
from pathlib import Path

import notes


class NotesTest(unittest.TestCase):
    def test_add_then_load(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "notes.json"
            notes.add(path, "Hello World")
            self.assertEqual(
                notes.load(path), [{"title": "Hello World", "slug": "hello-world"}]
            )


if __name__ == "__main__":
    unittest.main()
