import tempfile
import unittest
from pathlib import Path

from daily import check, claim, load_config


class DailyTest(unittest.TestCase):
    def test_claim_succeeds_once_a_day(self):
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "lessons"
            self.assertTrue(claim(state, "2026-01-01"))
            self.assertFalse(claim(state, "2026-01-01"))
            self.assertTrue(claim(state, "2026-01-02"))

    def test_check_drops_unknown_numbers_and_chains(self):
        result = {
            "fixed": [1, 2, 99],
            "duplicates": [
                {"number": 2, "of": 1},
                {"number": 3, "of": 2},  # chain: 2 is being closed
                {"number": 4, "of": 4},
                {"number": 99, "of": 1},
            ],
        }
        self.assertEqual(check(result, {1, 2, 3, 4}), ([1], {2: 1}))

    def test_check_never_closes_both_sides_of_a_pair(self):
        pair = [{"number": 1, "of": 2}, {"number": 2, "of": 1}]
        self.assertEqual(check({"fixed": [], "duplicates": pair}, {1, 2}), ([], {}))

    def test_shipped_config_is_valid(self):
        self.assertEqual(load_config()["label"], "lesson")


if __name__ == "__main__":
    unittest.main()
