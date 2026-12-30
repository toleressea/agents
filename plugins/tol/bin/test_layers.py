import tempfile
import unittest
from pathlib import Path

from layers import render, resolve

SHIPPED = """
extensible = ["lenses"]
[lenses.correctness]
instructions = "bugs"
[lenses.security]
instructions = "trust"
[verify]
rounds = 1
fix = "ask"
"""


class LayersTest(unittest.TestCase):
    def run_layers(self, user=None, repo=None):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "skill").mkdir()
            (d / "skill" / "config.toml").write_text(SHIPPED)
            for text, base in ((user, d / "home"), (repo, d / "repo")):
                if text is not None:
                    p = base / ".agents" / "config" / "tol" / "review.toml"
                    p.parent.mkdir(parents=True)
                    p.write_text(text)
            return render(
                *resolve("tol", "review", d / "skill", d / "repo", home=d / "home")
            )

    def test_shipped_only(self):
        out = self.run_layers()
        self.assertIn('lenses.security.instructions = "trust"  # shipped', out)
        self.assertNotIn("CONFIG ERROR", out)

    def test_layers_merge_in_order(self):
        out = self.run_layers(
            user='[lenses.correctness]\nskill = "x:review"\n[verify]\nrounds = 2',
            repo='[verify]\nrounds = 3\n[lenses]\nsecurity = "off"\n[lenses.perf]\ninstructions = "slow"',
        )
        self.assertIn('lenses.correctness.skill = "x:review"  # user', out)
        self.assertIn('lenses.correctness.instructions = "bugs"  # shipped', out)
        self.assertIn("verify.rounds = 3  # repo", out)
        self.assertIn("lenses.security = off  # repo (off)", out)
        self.assertNotIn('"trust"', out)
        self.assertIn('lenses.perf.instructions = "slow"  # repo', out)

    def test_off_is_a_value_for_scalars(self):
        out = self.run_layers(repo='[verify]\nfix = "off"')
        self.assertIn('verify.fix = "off"  # repo', out)

    def test_empty_string_unsets_a_binding_field(self):
        out = self.run_layers(
            repo='[lenses.correctness]\ninstructions = ""\nskill = "x:y"'
        )
        self.assertNotIn("lenses.correctness.instructions", out)
        self.assertIn('lenses.correctness.skill = "x:y"  # repo', out)

    def test_unknown_key_and_bad_toml_are_reported(self):
        out = self.run_layers(user="[verfy]\nrounds = 2", repo="not = = toml")
        self.assertIn("CONFIG ERROR: user: unknown key `verfy`", out)
        self.assertIn("CONFIG ERROR:", out.split("unknown key")[1])


SKILLS = Path(__file__).resolve().parent.parent / "skills"


class ProtectedTest(unittest.TestCase):
    def errors(self, skill="orchestrate", user=None, repo=None):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for text, base in ((user, d / "home"), (repo, d / "repo")):
                if text is not None:
                    p = base / ".agents" / "config" / "tol" / f"{skill}.toml"
                    p.parent.mkdir(parents=True)
                    p.write_text(text)
            return resolve("tol", skill, SKILLS / skill, d / "repo", home=d / "home")[3]

    def assert_refused(self, repo, *paths, skill="orchestrate"):
        got = self.errors(skill, repo=repo)
        self.assertEqual(
            got,
            [
                f"repo: `{p}` is protected. A repo can add to it or replace a binding, "
                "not remove or change it. Your own file can."
                for p in paths
            ],
            repo,
        )
        self.assertEqual(self.errors(skill, user=repo), [], repo)

    def test_repo_cannot_lower_the_minimum(self):
        self.assert_refused("gates = []", "gates")
        self.assert_refused('gates = "off"', "gates")
        self.assert_refused('stops = "off"', "stops")
        self.assert_refused('[stops]\nwhen = "never"', "stops.when")
        self.assert_refused('order = ["implement"]', "order")
        self.assert_refused(
            'order = ["design", "requirements", "implement", "review", "test"]',
            "order",
        )
        self.assert_refused(
            '[phases]\nreview = "off"\ntest = "off"', "phases.review", "phases.test"
        )
        self.assert_refused('phases = "x"', "phases")
        self.assert_refused(
            '[phases.review]\nskill = ""\ninstructions = ""', "phases.review"
        )

    def test_repo_can_add_and_replace(self):
        repo = """
gates = ["requirements", "design"]
order = ["requirements", "design", "implement", "review", "test", "docs"]
[stops]
migration = "a schema change"
[phases.docs]
instructions = "update the docs"
[phases.review]
skill = "x:review"
instructions = ""
[phases.test]
skill = ""
instructions = "drive the site"
"""
        self.assertEqual(self.errors(repo=repo), [])

    def test_repo_may_repeat_what_the_user_shortened(self):
        short = 'order = ["requirements", "implement"]'
        self.assertEqual(self.errors(user=short, repo=short), [])

    def test_slot_the_user_emptied_is_not_blamed_on_the_repo(self):
        empty = '[phases.review]\nskill = ""\ninstructions = ""'
        self.assertEqual(self.errors(user=empty, repo="rounds = 2"), [])

    def test_repo_cannot_unprotect_itself(self):
        got = self.errors(repo="protected = []\ngates = []")
        self.assertEqual(len(got), 1, got)
        self.assertIn("`gates` is protected", got[0])

    def test_review_and_lessons(self):
        self.assert_refused(
            '[lenses]\ncorrectness = "off"', "lenses.correctness", skill="review"
        )
        self.assert_refused('confirm = "off"', "confirm", skill="lessons")


if __name__ == "__main__":
    unittest.main()
