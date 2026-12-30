"""Checks the job list with fake servers: a broken PC, a PC that drops off the network, and unsafe folders. usage: python test_farm.py"""
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import farm
import worker


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def do_POST(self):
        self.do_GET()


def serve(port=0):
    s = ThreadingHTTPServer(("127.0.0.1", port), Fake)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


class Job:
    def __init__(self, name, act):
        self.name, self.frames, self.act, self.on = name, 1, act, []

    def encode(self, s):
        return b""

    def sample(self, s, pack):
        self.on.append(s.name)
        self.act(self, s)

    def decode(self, s, pack):
        pass


def main():
    d = Path(tempfile.mkdtemp())
    for bad in ("D:\\", "D:", "D:\\a b", "D:\\render; del x", "\\\\pc\\share", "D:\\render\\..\\.."):
        try:
            farm.worker_command(dict(folder=bad), "status")
        except farm.FarmError:
            continue
        raise AssertionError(f"unsafe folder accepted: {bad}")
    assert farm.worker_command(dict(folder="D:\\render"), "stop").endswith("-File D:\\render\\worker.ps1 stop")

    # save changes one table and keeps the rest of the file
    farm.CONFIG = worker.CONFIG = d / "farm.toml"
    text = "# mine\n[workers.a]\nspeed = 1.0 \nkey = 'x'\n\n[workers.b]\nspeed = 2.0\n"
    worker.CONFIG.write_text(text)
    worker.save("a", speed=0.5, max_frames=37)
    worker.save("b", max_frames=81)
    assert worker.CONFIG.read_text() == "# mine\n[workers.a]\nspeed = 0.5\nkey = 'x'\nmax_frames = 37\n\n[workers.b]\nspeed = 2.0\nmax_frames = 81\n", worker.CONFIG.read_text()

    # a broken PC gives its jobs to the good one
    good, broken = serve(), serve()

    def act(job, s):
        time.sleep(0.05)
        if s.name == "broken":
            raise RuntimeError("no memory")

    w = d / "w.toml"
    w.write_text("".join(f'[workers.{n}]\nurl = "http://127.0.0.1:{s.server_port}"\n' for n, s in (("good", good), ("broken", broken))))
    J = [Job(f"j{i}", act) for i in range(8)]
    farm.farm(J, w, d)
    assert all(j.on[-1] == "good" for j in J) and any("broken" in j.on for j in J)

    # a helper drops off the network in the middle of a job, comes back, and gets the same job again
    helper = [serve()]
    port = helper[0].server_port
    farm.ssh = lambda w: [sys.executable, "-c", "import time;time.sleep(60)"]

    def drop(job, s):
        if len(job.on) == 1:
            helper[0].shutdown()
            helper[0].server_close()
            threading.Timer(3, lambda: helper.__setitem__(0, serve(port))).start()
            raise RuntimeError("stopped answering")

    w.write_text(f'[workers.home]\nurl = "http://127.0.0.1:{good.server_port}"\nencode = true\nsample = false\n[workers.away]\nssh = "x"\nlocal_port = {port}\n')
    j = Job("clip", drop)
    farm.farm([j], w, d)
    assert j.on == ["away", "away"], j.on
    print("ok")


if __name__ == "__main__":
    main()
