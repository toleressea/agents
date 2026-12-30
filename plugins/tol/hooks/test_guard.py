import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import guard

B, P = "Bash", "PowerShell"
BLOCK, ALLOW = True, False


def sh(tool, command, blocked):
    return (tool, {"command": command}, blocked)


TABLE = [
    sh(B, "git stash", BLOCK),
    sh(B, "git stash list", BLOCK),
    sh(B, "git -C /repo stash", BLOCK),
    sh(B, 'git -C "my dir" -c a=b --no-pager stash pop', BLOCK),
    sh(B, "git --git-dir=.git --work-tree . stash apply", BLOCK),
    sh(B, "/usr/bin/git stash", BLOCK),
    sh(B, '"C:\\Program Files\\Git\\bin\\git.exe" stash', BLOCK),
    sh(B, "git add . && git stash", BLOCK),
    sh(B, "git status; git stash", BLOCK),
    sh(B, "true || git stash", BLOCK),
    sh(B, "git log | git stash", BLOCK),
    sh(B, "git status\ngit stash", BLOCK),
    sh(B, "x=$(git stash)", BLOCK),
    sh(B, 'echo "$(git stash)"', BLOCK),
    sh(B, "echo `git stash`", BLOCK),
    sh(B, "(cd a && git stash)", BLOCK),
    sh(B, "if true; then git stash; fi", BLOCK),
    sh(B, "GIT_PAGER=cat git stash", BLOCK),
    sh(B, "bash -c 'git stash'", BLOCK),
    sh(B, "timeout 5m git stash", BLOCK),
    sh(B, "git \\\n stash", BLOCK),
    sh(B, "git status 2>&1 && git stash > out.txt", BLOCK),
    sh(P, "git.exe stash", BLOCK),
    sh(P, "git -C D:\\repo stash", BLOCK),
    sh(P, "git status; git stash", BLOCK),
    sh(P, "$x = git stash", BLOCK),
    sh(P, "Write-Output $(git stash)", BLOCK),
    sh(P, "& 'C:\\Program Files\\Git\\bin\\git.exe' stash", BLOCK),
    sh(P, "if ($true) {git stash}", BLOCK),
    sh(B, 'git commit -m "never use git stash"', ALLOW),
    sh(B, "git commit -m 'a; git stash'", ALLOW),
    sh(B, "echo git stash", ALLOW),
    sh(B, 'echo "run `whoami`, not \\$(git stash)"', ALLOW),
    sh(B, "git commit -F - <<'EOF'\ngit stash\ncat .env\nEOF", ALLOW),
    sh(
        B,
        "git commit -m \"$(cat <<'EOF'\ndocs: don't run git stash (ever)\nEOF\n)\"",
        ALLOW,
    ),
    sh(B, "git status # git stash", ALLOW),
    sh(B, "git log --grep stash", ALLOW),
    sh(B, "git -C stash status", ALLOW),
    sh(B, "git switch -c wip/stash", ALLOW),
    sh(P, "git commit -m @'\ndon't run git stash\n'@", ALLOW),
    sh(P, 'git commit -m "no `"git stash`" here"', ALLOW),
    sh(B, "cat .env", BLOCK),
    sh(B, "cat ./config/.env.local", BLOCK),
    sh(B, "head -n 3 .env.production", BLOCK),
    sh(B, "grep KEY .env", BLOCK),
    sh(B, "grep -e KEY .env", BLOCK),
    sh(B, "sed -n 1p .env", BLOCK),
    sh(B, "cat < .env", BLOCK),
    sh(B, "cat $(pwd)/.env", BLOCK),
    sh(B, "cat .env*", BLOCK),
    sh(B, "ls && cat '.env'", BLOCK),
    sh(B, "find . -name x | xargs cat .env", BLOCK),
    sh(P, "Get-Content .env", BLOCK),
    sh(P, "gc D:\\app\\.env.local", BLOCK),
    sh(P, "type .env", BLOCK),
    sh(P, "Get-Content -Path:.env", BLOCK),
    sh(P, "Select-String -Pattern KEY -Path .env", BLOCK),
    sh(P, "Select-String KEY .env", BLOCK),
    sh(B, "cat .env.example", ALLOW),
    sh(B, "cat .env.local.template", ALLOW),
    sh(B, "cat .envrc", ALLOW),
    sh(B, "grep .env .gitignore", ALLOW),
    sh(B, "grep -rn --exclude .env KEY src", ALLOW),
    sh(B, "rg -g '!.env' KEY", ALLOW),
    sh(B, "docker run --env-file .env img", ALLOW),
    sh(B, "source .env && ./run.sh", ALLOW),
    sh(B, "set -a; . ./.env; set +a", ALLOW),
    sh(B, "cp .env.example .env", ALLOW),
    sh(B, "cat .env.example > .env", ALLOW),
    sh(B, "echo 'cat .env'", ALLOW),
    sh(B, 'git commit -m "stop: cat .env"', ALLOW),
    sh(B, "cat <<EOF > notes.md\ncat .env\nEOF", ALLOW),
    sh(B, "ls -la .env", ALLOW),
    ("Read", {"file_path": "/repo/.env"}, BLOCK),
    ("Read", {"file_path": "D:\\repo\\.env.local"}, BLOCK),
    ("Read", {"file_path": "/repo/.env.example"}, ALLOW),
    ("Read", {"file_path": "/repo/env.py"}, ALLOW),
    ("Grep", {"pattern": "KEY", "path": "/repo/.env"}, BLOCK),
    ("Grep", {"pattern": "KEY", "glob": "**/.env*"}, BLOCK),
    ("Grep", {"pattern": "\\.env", "path": "/repo"}, ALLOW),
    ("Grep", {"pattern": "KEY", "glob": "!.env"}, ALLOW),
    ("Write", {"file_path": "/repo/.env"}, ALLOW),
]


class RulesTest(unittest.TestCase):
    def test_table(self):
        for tool, tool_input, blocked in TABLE:
            with self.subTest(tool=tool, input=tool_input):
                self.assertEqual(bool(guard.reason(tool, tool_input)), blocked)


class HookTest(unittest.TestCase):
    STASH = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git stash"}})

    def hook(self, payload, config=None, repo=None):
        with tempfile.TemporaryDirectory() as d:
            for folder, text in (("home", config), ("repo", repo)):
                path = Path(d, folder, ".agents", "config", "tol", "command-guard.toml")
                path.parent.mkdir(parents=True)
                if text is not None:
                    path.write_text(text)
            home = str(Path(d, "home"))
            return subprocess.run(
                [sys.executable, "-S", guard.__file__],
                input=payload.encode(),
                cwd=Path(d, "repo"),
                env=os.environ | {"HOME": home, "USERPROFILE": home},
                capture_output=True,
                check=False,
            )

    def test_off_by_default(self):
        self.assertEqual(self.hook(self.STASH).returncode, 0)
        self.assertEqual(self.hook(self.STASH, "enabled = false").returncode, 0)

    def test_the_user_config_turns_it_on(self):
        done = self.hook(self.STASH, "enabled = true")
        self.assertEqual(done.returncode, 2)
        self.assertIn(b"worktree", done.stderr)

    def test_a_repo_cannot_turn_it_on_or_off(self):
        self.assertEqual(self.hook(self.STASH, repo="enabled = true").returncode, 0)
        done = self.hook(self.STASH, "enabled = true", repo="enabled = false")
        self.assertEqual(done.returncode, 2)

    def test_any_error_lets_the_call_through(self):
        for payload, config in (
            ("", "enabled = true"),
            ("not json", "enabled = true"),
            ("[1]", "enabled = true"),
            ('{"tool_name": "Bash", "tool_input": {"command": 5}}', "enabled = true"),
            (self.STASH, "enabled ="),
        ):
            with self.subTest(payload=payload, config=config):
                self.assertEqual(self.hook(payload, config).returncode, 0)

    def test_hooks_json_runs_this_script(self):
        hooks = json.loads(Path(guard.__file__).with_name("hooks.json").read_text())
        (entry,) = hooks["hooks"]["PreToolUse"]
        self.assertEqual(entry["matcher"], "Bash|PowerShell|Read|Grep")
        self.assertIn("hooks/guard.py", entry["hooks"][0]["command"])


if __name__ == "__main__":
    unittest.main()
