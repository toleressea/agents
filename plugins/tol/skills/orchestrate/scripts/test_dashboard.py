import json
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from dashboard import make_server


def git(repo, *args):
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args]
    return subprocess.run(
        cmd, cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


class DashboardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.repo = Path(tmp.name) / "runs", Path(tmp.name) / "repo"
        self.root.mkdir()
        self.repo.mkdir()
        server = make_server(self.root)
        self.port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def get(self, path, host=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}")
        if host:
            req.add_header("Host", host)
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.read().decode()

    def write(self, name, text):
        (self.root / name).mkdir()
        (self.root / name / "state.json").write_text(text, encoding="utf-8")

    def test_merged_follows_the_base_branch(self):
        git(self.repo, "init", "--initial-branch=main")
        git(self.repo, "commit", "--allow-empty", "--message=base")
        merged = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-b", "orch/x")
        git(self.repo, "commit", "--allow-empty", "--message=work")
        open_sha = git(self.repo, "rev-parse", "HEAD")
        items = [
            {"id": "a", "commits": [{"sha": merged}]},
            {"id": "b", "commits": [{"sha": open_sha}]},
            {"id": "c", "commits": []},
        ]
        state = {"repo": str(self.repo), "base": "main", "items": items}
        self.write("run", json.dumps(state))
        (run,) = json.loads(self.get("/runs"))
        self.assertEqual(run["merged"], {"a": True, "b": False, "c": False})

    def test_a_broken_run_does_not_hide_the_others(self):
        self.write("half", '{"items": [')
        self.write("odd", '{"items": ["text"]}')
        self.write("good", '{"items": []}')
        self.assertEqual([r["dir"] for r in json.loads(self.get("/runs"))], ["good"])

    def test_only_loopback_host_names_are_served(self):
        self.assertIn("<title>orchestrate", self.get("/"))
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/runs", host="evil.example")
        self.assertEqual(e.exception.code, 403)
        e.exception.close()


if __name__ == "__main__":
    unittest.main()
