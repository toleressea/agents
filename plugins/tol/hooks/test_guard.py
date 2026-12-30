import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import guard

PLUGIN = Path(__file__).resolve().parents[1]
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
    sh(B, "grep KEY .env", ALLOW),
    sh(B, "grep -e KEY .env", ALLOW),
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
    sh(P, "Select-String -Pattern KEY -Path .env", ALLOW),
    sh(P, "Select-String KEY .env", ALLOW),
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
    # text that only looks like a file name, in a search
    sh(B, 'grep -rn -A 3 "\\.env" src', ALLOW),
    sh(B, 'rg -t py "\\.env"', ALLOW),
    sh(B, 'rg -C 2 "\\.env"', ALLOW),
    sh(B, "grep -m 1 .env README.md", ALLOW),
    sh(B, 'grep -F ".env" README.md', ALLOW),
    sh(B, 'grep -E -n ".env" README.md', ALLOW),
    sh(P, 'Select-String -Path a.md -SimpleMatch ".env"', ALLOW),
    sh(P, "Get-Content * -Exclude .env", ALLOW),
    sh(B, "jq .env package.json", ALLOW),
    # one row for each word list
    sh(B, "sudo cat .env", BLOCK),
    sh(B, "sh -lc 'git stash'", BLOCK),
    sh(B, "git --namespace x stash", BLOCK),
    sh(B, "cat .env.sample", ALLOW),
    sh(P, "Get-Content -LiteralPath:.env", BLOCK),
    sh(P, "foreach ($l in Get-Content .env) {}", BLOCK),
    sh(P, "$a=git stash list", BLOCK),
    ("Read", {"file_path": "/repo/.env"}, BLOCK),
    ("Read", {"file_path": "D:\\repo\\.env.local"}, BLOCK),
    ("Read", {"file_path": "/repo/.env.example"}, ALLOW),
    ("Read", {"file_path": "/repo/env.py"}, ALLOW),
    ("Grep", {"pattern": "KEY", "path": "/repo/.env"}, ALLOW),
    ("Grep", {"pattern": "KEY", "glob": "**/.env*"}, ALLOW),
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
        # only the boolean counts
        for text in ('enabled = "false"', 'enabled = "true"', "enabled = 1"):
            self.assertEqual(self.hook(self.STASH, text).returncode, 0, text)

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

    def test_hooks_json_starts_python_only_for_calls_that_can_matter(self):
        hooks = json.loads(Path(guard.__file__).with_name("hooks.json").read_text())
        (entry,) = hooks["hooks"]["PreToolUse"]
        self.assertEqual(entry["matcher"], "Bash|PowerShell|Read")
        self.assertEqual(
            [h["if"] for h in entry["hooks"]],
            [
                "Bash(*stash*)",
                "Bash(*.env*)",
                # the filter drops `< file`, so `cat < .env` is only `cat` to it
                "Bash(cat)",
                "PowerShell(*stash*)",
                "PowerShell(*.env*)",
                "Read(//**/.env*)",
            ],
        )
        self.assertEqual(len({h["command"] for h in entry["hooks"]}), 1)

    def run_hook_command(self, root, cwd):
        """Run the command of hooks.json as Claude Code does, with `root` as the plugin."""
        hooks = json.loads(Path(guard.__file__).with_name("hooks.json").read_text())
        command = hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertTrue(command.startswith("python3 "))
        argv = [
            a.replace("${CLAUDE_PLUGIN_ROOT}", Path(root).as_posix())
            for a in shlex.split(command)[1:]
        ]
        home = str(Path(cwd, "home"))
        path = Path(home, ".agents", "config", "tol", "command-guard.toml")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("enabled = true")
        return subprocess.run(
            [sys.executable, *argv],
            input=self.STASH.encode(),
            cwd=cwd,
            env=os.environ | {"HOME": home, "USERPROFILE": home},
            capture_output=True,
            timeout=30,
            check=False,
        ).returncode

    def test_a_missing_or_broken_script_never_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            # exit 2 blocks the call, any other code lets it through
            self.assertNotEqual(self.run_hook_command(Path(d, "gone"), d), 2)
            broken = Path(d, "broken", "hooks")
            broken.mkdir(parents=True)
            Path(broken, "guard.py").write_text("def (:")
            self.assertNotEqual(self.run_hook_command(broken.parent, d), 2)
            self.assertEqual(self.run_hook_command(PLUGIN, d), 2)

    def test_the_session_folder_cannot_plant_a_module(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("guard", "os", "json", "tomllib"):
                Path(d, f"{name}.py").write_text("raise SystemExit(2)")
            self.assertNotEqual(self.run_hook_command(Path(d, "gone"), d), 2)


if __name__ == "__main__":
    unittest.main()
