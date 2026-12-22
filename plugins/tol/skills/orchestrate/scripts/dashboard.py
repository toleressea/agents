"""Live page for every orchestrate run. Standard library only, loopback only.

usage: dashboard.py start | stop | serve [port]

start  reuses the running server or starts a detached one, and prints its URL
stop   stops it
serve  runs in the foreground: GET / is the page, GET /runs is every run as JSON
"""

import http.server
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "assets" / "dashboard.html"
ROOT = Path.home() / ".agents" / "orchestrate-runs"
MERGE_CHECK_SECONDS = 60  # the page polls every 3 s, so a git answer is reused


def is_merged(state, sha, cache):
    repo, base = state.get("repo"), state.get("base")
    # a value that starts with "-" would reach git as an option
    if not (repo and base and sha) or str(base).startswith("-") or sha.startswith("-"):
        return False
    key = (repo, base, sha)
    if key in cache and time.time() - cache[key][1] < MERGE_CHECK_SECONDS:
        return cache[key][0]
    try:
        cmd = ["git", "merge-base", "--is-ancestor", sha, base]
        done = subprocess.run(
            cmd, check=False, cwd=repo, capture_output=True, timeout=10
        )
        merged = done.returncode == 0
    except (OSError, subprocess.SubprocessError):
        merged = False
    cache[key] = (merged, time.time())
    return merged


def runs(root, cache):
    out = []
    for path in sorted(Path(root).glob("*/state.json")):
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
            merged = {}
            for item in state.get("items") or []:
                commits = item.get("commits") or []
                merged[item["id"]] = bool(commits) and is_merged(
                    state, commits[-1]["sha"], cache
                )
            mtime = path.stat().st_mtime
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            # a run being written must not blank the others
            print(f"skipped {path}: {e!r}", file=sys.stderr)
            continue
        out.append(
            {"dir": path.parent.name, "mtime": mtime, "state": state, "merged": merged}
        )
    return out


def make_server(root, port=0):
    cache = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            # another site can point its own host name at loopback and read this page
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost"):
                return self.reply(403, "", "text/plain")
            if self.path == "/":
                page = PAGE.read_text(encoding="utf-8")
                return self.reply(200, page, "text/html; charset=utf-8")
            if self.path == "/runs":
                return self.reply(
                    200, json.dumps(runs(root, cache)), "application/json"
                )
            self.reply(404, "", "text/plain")

        def reply(self, code, body, kind):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)


def running(root):
    """The port and pid of a live server, or None. The page proves the pid is ours."""
    try:
        port, pid = map(int, (Path(root) / ".tol-server").read_text().split())
        url = f"http://127.0.0.1:{port}/"
        with urllib.request.urlopen(url, timeout=2) as r:
            return (port, pid) if b"<title>orchestrate" in r.read() else None
    except (OSError, ValueError):
        return None


def start(root):
    Path(root).mkdir(parents=True, exist_ok=True)
    if not (live := running(root)):
        # detached, so the page outlives the agent's shell
        flags = (
            {
                "creationflags": subprocess.CREATE_NO_WINDOW
                | subprocess.CREATE_NEW_PROCESS_GROUP
            }
            if os.name == "nt"
            else {"start_new_session": True}
        )
        null = subprocess.DEVNULL
        cmd = [sys.executable, "-I", os.path.abspath(__file__), "serve"]
        subprocess.Popen(cmd, stdin=null, stdout=null, stderr=null, cwd=root, **flags)
        for _ in range(50):
            time.sleep(0.1)
            if live := running(root):
                break
        else:
            sys.exit("dashboard did not start")
    return f"http://127.0.0.1:{live[0]}/"


def main(argv):
    action = argv[1] if len(argv) > 1 else ""
    if action == "start":
        print(start(ROOT))
    elif action == "stop":
        live = running(ROOT)
        if live:
            os.kill(live[1], signal.SIGTERM)
            (ROOT / ".tol-server").unlink(missing_ok=True)
        print("stopped" if live else "not running")
    elif action == "serve":
        server = make_server(ROOT, int(argv[2]) if len(argv) > 2 else 0)
        port = server.server_address[1]
        (ROOT / ".tol-server").write_text(f"{port} {os.getpid()}")
        print(f"http://127.0.0.1:{port}/", flush=True)
        server.serve_forever()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
