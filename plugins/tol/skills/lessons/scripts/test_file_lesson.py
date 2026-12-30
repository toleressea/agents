import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import file_lesson
from daily import CLANKERS
from file_lesson import approved, redact

CODE = "ab12cd34"
TEXT = "review: accents é and 🦊 break\n\nThe skill printed é as ?."


def entry(text=f"file {CODE}", **fields):
    return {"type": "user", "message": {"content": text}, **fields}


def says(*entries):
    return approved([json.dumps(e, ensure_ascii=False) for e in entries], CODE)


class ApprovalText(unittest.TestCase):
    def test_accepts_the_users_own_message(self):
        for text in (
            f"file {CODE}",
            f"  yes, please FILE `{CODE.upper()}` now\n",
            f"File\n{CODE}.",
            f"`file {CODE}`",
        ):
            self.assertTrue(says(entry(text)), text)
            self.assertTrue(says(entry([{"type": "text", "text": text}])), text)
        self.assertTrue(says(entry(origin={"kind": "human"})))
        self.assertTrue(says(entry(origin=None)))

    def test_refuses_every_other_kind_of_entry(self):
        result = [{"type": "tool_result", "content": f"file {CODE}"}]
        text = [{"type": "text", "text": f"file {CODE}"}]
        for bad in (
            entry(type="assistant"),
            entry(type="queue-operation"),
            entry(isMeta=True),
            entry(isSidechain=True),
            entry(isCompactSummary=True),
            entry(result),
            entry(result + text),
            entry(toolUseResult={"stdout": ""}),
            entry(origin={"kind": "peer"}),
            entry(origin={"kind": "task-notification"}),
            entry(f"<command-args>file {CODE}</command-args>"),
            entry(f" [from another tool] file {CODE}"),
            entry(None),
            {"type": "user"},
            [CODE],
        ):
            self.assertFalse(says(bad), bad)
        self.assertFalse(approved([f"not json file {CODE}"], CODE))

    def test_refuses_other_text(self):
        line = f"{file_lesson.APPROVE} {CODE}"
        for text in (
            CODE,
            "file ab12cd35",
            f"file {CODE}0",
            f"profile {CODE}",
            f"do not file {CODE}",
            f"don't file {CODE}",
            line,
            f"why do I see this?\n> {line}",
            f"To approve, the user\n> types: `file {CODE}`",
        ):
            self.assertFalse(says(entry(text)), text)
        self.assertTrue(says(entry(f"> {line}\nyes, file {CODE}")))

    def test_the_last_answer_counts(self):
        yes, no = entry(), entry(f"wait, do not file {CODE}")
        self.assertFalse(says(yes, no))
        self.assertTrue(says(no, yes))
        self.assertTrue(says(yes, entry("thanks")))


class Filing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / ".agents" / "lessons"
        self.sh = mock.Mock(return_value="https://example.com/issues/1")
        env = {
            "HOME": tmp.name,
            "USERPROFILE": tmp.name,
            "CLAUDE_CODE_SESSION_ID": "s1",
            "CLAUDE_CONFIG_DIR": str(self.home / "claude"),
        }
        for patch in (
            mock.patch.dict(os.environ, env),
            mock.patch("file_lesson.STATE", self.state),
            mock.patch("daily.STATE", self.state),
            mock.patch("file_lesson.sh", self.sh),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def call(self, *args):
        """(exit code, output)"""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                file_lesson.main(list(args))
            except SystemExit as e:
                return e.code, out.getvalue()
        return 0, out.getvalue()

    def draft(self, text=TEXT, *args):
        source = self.home / "lesson.md"
        source.write_text(text, encoding="utf-8")
        status, out = self.call("draft", str(source), *args)
        self.assertEqual(status, 0)
        return out.split()[-1], out

    def say(self, text, project="p"):
        folder = self.home / "claude" / "projects" / project
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "s1.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry(text)) + "\n")

    def refused(self, code, reason):
        status, out = self.call("file", code)
        self.assertEqual(status, 1)
        self.assertIn(reason, out)
        self.assertIn("The skill printed é as ?.", out)
        self.assertTrue((self.state / "drafts" / f"{code}.json").is_file())

    def test_files_the_approved_text(self):
        code, _ = self.draft()
        self.say(f"yes, file {code}")
        self.assertEqual(self.call("file", code), (0, "https://example.com/issues/1\n"))
        self.sh.assert_called_once_with(
            "gh", "issue", "create", "--label", "lesson",
            "--title", "review: accents é and 🦊 break",
            "--repo", "toleressea/agents", "--body-file", "-",
            input=f"The skill printed é as ?.\n\n{CLANKERS}",
        )  # fmt: skip
        self.assertEqual(list((self.state / "drafts").iterdir()), [])

    def test_files_a_comment(self):
        code, out = self.draft("Seen again.\n\nTwice.", "comment", "12")
        self.assertIn("comment on issue 12", out)
        self.say(f"file {code}")
        self.assertEqual(self.call("file", code)[0], 0)
        self.assertEqual(self.sh.call_args.args[:4], ("gh", "issue", "comment", "12"))

    def test_refuses_without_an_approval(self):
        code, _ = self.draft()
        self.refused(code, "found 0 transcripts")
        self.say("looks good")
        self.refused(code, "has not approved")
        self.say(f"file {code}", project="other")
        self.refused(code, "found 2 transcripts")
        with mock.patch.dict(os.environ):
            del os.environ["CLAUDE_CODE_SESSION_ID"]
            self.refused(code, "no session")
        self.sh.assert_not_called()

    def test_refuses_a_changed_draft(self):
        code, _ = self.draft()
        self.say(f"file {code}")
        path = self.state / "drafts" / f"{code}.json"
        changed = json.loads(path.read_text(encoding="utf-8")) | {"title": "other"}
        path.write_text(json.dumps(changed), encoding="utf-8")
        self.refused(code, "changed after")
        self.sh.assert_not_called()

    def test_confirm_off_counts_from_the_user_layer_only(self):
        code, _ = self.draft()
        repo = self.home / "repo"
        for root in (repo, self.home):
            config = root / ".agents" / "config" / "tol" / "lessons.toml"
            config.parent.mkdir(parents=True)
            config.write_text('confirm = "off"\n')
            if root == repo:
                with contextlib.chdir(repo):
                    self.refused(code, "found 0 transcripts")
        self.assertEqual(self.call("file", code)[0], 0)

    def test_a_failure_of_gh_prints_its_message_and_the_draft(self):
        code, _ = self.draft()
        self.say(f"file {code}")
        self.sh.side_effect = RuntimeError("exit 1: label not found")
        self.refused(code, "label not found")
        self.sh.side_effect = subprocess.TimeoutExpired("gh", 300)
        self.refused(code, "Look for the issue")
        self.sh.side_effect = FileNotFoundError("gh is missing")
        self.refused(code, "gh is missing")

    def test_refuses_bad_input(self):
        source = self.home / "lesson.md"
        for text in ("", "title only", "title\nno empty line"):
            source.write_text(text)
            with self.assertRaises(ValueError):
                self.call("draft", str(source))
        for code in ("../../x", "00000000"):
            with self.assertRaises(ValueError):
                self.call("file", code)

    def test_prints_every_character_on_a_legacy_console(self):
        source = self.home / "lesson.md"
        source.write_text(TEXT, encoding="utf-8")
        p = subprocess.run(
            [sys.executable, file_lesson.__file__, "draft", str(source)],
            check=True,
            capture_output=True,
            env=os.environ | {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"},
        )
        out = p.stdout.decode("utf-8")
        self.assertIn("Title: review: accents é and 🦊 break", out)
        self.assertIn(CLANKERS, out)


class Redaction(unittest.TestCase):
    def test_removes_each_kind(self):
        x = "Zz9" * 12
        begin, end = ("-----" + w + " RSA PRIVATE KEY-----" for w in ("BEGIN", "END"))
        samples = {
            "private key": [f"{begin}\n{x}\n{end}", f"{begin}\n{x}"],
            "URL with a password": [f"postgres://bob:{x}@db.internal/{x}"],
            "connection string": [
                f"Server=db.internal;Database=x;User Id=bob;Password={x}",
                f"DefaultEndpointsProtocol=https;AccountName=bob;AccountKey={x}==",
            ],
            "token": [
                "ghp" + "_" + x,
                "github" + "_pat_" + x,
                "sk-" + "ant-api03-" + x,
                "sk-" + "proj-" + x,
                "xox" + "b-1-" + x,
                "AKIA" + "Z9" * 8,
                "AIza" + x,
                "eyJ" + x + ".eyJ" + x + "." + x,
                "Bearer " + x,
            ],
            "secret value": [
                f"password: {x}",
                f'"api_key": "{x} {x}"',
                f"AWS_SECRET_ACCESS_KEY={x}",
                f"--token {x}",
                f"clientSecret = '{x}'",
            ],
            "email address": [f"bob.{x}@mail.example.com"],
            "home folder": [
                rf"C:\Users\{x}\code",
                rf"C:\\Users\\{x}\\code",
                rf"C:\Users\Bob {x}\code",
                f"c:/users/{x}",
                f"/c/Users/{x}/code",
                f"/mnt/c/Users/{x}/code",
                f"/Users/{x}/code",
                f"file:///home/{x}/code",
            ],
        }
        for what, texts in samples.items():
            for text in texts:
                clean, found = redact(f"see {text} here", "/srv/people/bob")
                self.assertNotIn(x, clean, text)
                self.assertNotIn("bob", clean.lower(), text)
                self.assertEqual(dict(found), {what: 1}, text)

    def test_removes_the_real_home_in_each_form(self):
        home = Path.cwd().anchor + os.path.join("srv", "people", "Bob B")
        for text in (
            home,
            home.replace("\\", "/"),
            home.replace("\\", "\\\\"),
            "/d/srv/people/Bob B",
            "projects/D--srv-people-Bob-B",
        ):
            self.assertNotIn("Bob", redact(f"in {text}/x", home)[0], text)
        self.assertIn("Bobby", redact("/srv/people/Bobby", "/srv/people/Bob")[0])

    def test_keeps_ordinary_text(self):
        text = (
            "It used 5000 tokens: too many. max_tokens=4096, npm i pkg@1.2.3, "
            "see https://example.com:443/home/page and ~/.claude, a password prompt, "
            "x = 1; y = 2; use a bearer token."
        )
        self.assertEqual(redact(text, "/srv/people/bob"), (text, {}))


if __name__ == "__main__":
    unittest.main()
