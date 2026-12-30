"""Shares jobs between ComfyUI servers. One server encodes and decodes, all of them sample the next free job.

The server list is the [workers] table of ~/.agents/config/tol/render-farm.toml.
"""
import json
import os
import re
import subprocess
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

CONFIG = Path("~/.agents/config/tol/render-farm.toml")
MAX_ERRORS = 3


class FarmError(Exception):
    """A problem the operator can fix."""


def node(cls, **inputs):
    return {"class_type": cls, "inputs": inputs}


def ssh(w):
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=30"]
    return cmd + (["-i", os.path.expanduser(w["key"]), "-o", "IdentitiesOnly=yes"] if w.get("key") else [])


def worker_command(w, action):
    """The only kind of command that runs on a helper: worker.ps1 in the farm's folder with one of its fixed actions."""
    if not re.fullmatch(r"[A-Za-z]:(\\\w[\w.-]*)+", w["folder"]):
        raise FarmError(f"folder must look like D:\\render, without spaces: {w['folder']}")
    return f"powershell -NoProfile -ExecutionPolicy Bypass -File {w['folder']}\\worker.ps1 {action}"


class Server:
    def __init__(self, name, w, log_dir):
        self.name, self.w = name, w
        self.speed = w.get("speed", 1.0)
        self.alive = False
        self.max_frames = w.get("max_frames", 10**6)
        self.url = w.get("url") or f"http://127.0.0.1:{w['local_port']}"
        self.tunnel, self.log = None, log_dir / f"{name}.log"
        self.log.unlink(missing_ok=True)
        if w.get("ssh") and not self.up():
            self.connect()

    def connect(self):
        """Opens the tunnel and starts the server. A server that is still running after a network drop is used again."""
        if self.tunnel:
            self.tunnel.kill()
            self.tunnel.wait()
        w = self.w
        cmd = ssh(w) + ["-o", "ExitOnForwardFailure=yes", "-L", f"127.0.0.1:{w['local_port']}:127.0.0.1:{w.get('port', 8199)}", w["ssh"]]
        cmd += [w.get("start") or worker_command(w, "start")] if w.get("start") or w.get("folder") else ["-N"]
        with open(self.log, "a") as f:
            self.tunnel = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=f)

    def up(self):
        try:
            self.get("/system_stats", 3)
            return True
        except OSError:
            return False

    def close(self):
        if self.tunnel:
            if self.w.get("folder"):  # closing SSH alone leaves the server running on the helper
                try:
                    subprocess.run(ssh(self.w) + [self.w["ssh"], worker_command(self.w, "stop")], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
                except subprocess.TimeoutExpired:
                    print(f"{self.name} did not answer. Its server may still run, stop it later with worker.py stop {self.name}")
            self.tunnel.kill()
            self.tunnel.wait()

    def get(self, path, timeout=30):
        return urllib.request.urlopen(self.url + path, timeout=timeout).read()

    def upload(self, name, data):
        e = uuid.uuid4().hex
        field = lambda k, v: f'--{e}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        body = field("subfolder", "fanedit") + field("overwrite", "true")
        body += f'--{e}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + data + f"\r\n--{e}--\r\n".encode()
        req = urllib.request.Request(self.url + "/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={e}"})
        urllib.request.urlopen(req, timeout=300).read()

    def download(self, name, folder="fanedit"):
        return self.get("/view?" + urllib.parse.urlencode(dict(filename=name, subfolder=folder, type="output")), 300)

    def run(self, graph, front=False, limit=7200):
        """Queues a graph, waits for it and returns its outputs."""
        body = json.dumps({"prompt": graph, "front": front}).encode()
        req = urllib.request.Request(self.url + "/prompt", body, {"Content-Type": "application/json"})
        try:
            job = json.load(urllib.request.urlopen(req, timeout=60))["prompt_id"]
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{self.name} refused the job: {e.read().decode(errors='replace')[:500]}") from None
        end, misses, polls = time.time() + limit, 0, 0
        while time.time() < end:
            polls += 1
            try:
                h = json.loads(self.get(f"/history/{job}"))
                misses = 0
            except OSError:
                misses += 1
                if misses > 10:
                    raise RuntimeError(f"{self.name} stopped answering") from None
                h = {}
            if job in h:
                if h[job]["status"]["status_str"] != "success":
                    msg = [m[1].get("exception_message", "") for m in h[job]["status"]["messages"] if m[0] == "execution_error"]
                    raise RuntimeError(f"{self.name}: {' '.join(msg)[:500]}")
                return h[job]["outputs"]
            if polls % 30 == 0 and not misses and self.lost(job):
                raise RuntimeError(f"{self.name} restarted and lost the job")
            time.sleep(1)
        raise RuntimeError(f"{self.name}: job took longer than {limit} s")

    def lost(self, job):
        """True when a server that restarted knows nothing about the job any more."""
        try:
            q = json.loads(self.get("/queue"))
            waiting = any(job in str(x) for x in q["queue_running"] + q["queue_pending"])
            return not waiting and job not in json.loads(self.get(f"/history/{job}"))
        except (OSError, KeyError):
            return False

    def free(self):
        """Unloads the models. The text model left in GPU memory made other work on that PC ten times slower."""
        body = json.dumps(dict(unload_models=True, free_memory=True)).encode()
        urllib.request.urlopen(urllib.request.Request(self.url + "/free", body, {"Content-Type": "application/json"}), timeout=60).read()


def farm(jobs, config, log_dir):
    """jobs: objects with .name, .frames and the steps encode(server), sample(server, pack), decode(server, pack)."""
    path = Path(config or CONFIG).expanduser()
    if not path.exists():
        raise FarmError(f"no server list at {path}, see the render-farm skill")
    W = {k: w for k, w in tomllib.loads(path.read_text(encoding="utf-8")).get("workers", {}).items() if isinstance(w, dict) and w.get("use", True)}
    if not W:
        raise FarmError(f"{path} lists no [workers]")
    servers, start = [Server(k, w, log_dir) for k, w in W.items()], time.time()
    say = lambda *a: print(f"{time.time() - start:5.0f} s", *a, flush=True)
    try:
        home = next((s for s in servers if s.w.get("encode")), servers[0])
        wait_up(home, 240)
        packs = {}
        for j in jobs:  # encode everything first, so the big model loads only once
            packs[j.name] = j.encode(home)
        home.free()
        say(f"{len(jobs)} jobs encoded on {home.name}")
        todo, failed_on, busy, lock = list(jobs), set(), [0], threading.Lock()

        def back(s):
            """Waits up to half an hour for a helper whose network dropped, as long as there is work."""
            end = time.time() + 1800
            while time.time() < end and (todo or busy[0]):
                if s.w.get("ssh"):
                    s.connect()
                try:
                    wait_up(s, 60)
                    return True
                except FarmError:
                    time.sleep(10)
            return False

        def work(s):
            try:
                wait_up(s, 240)
                s.alive = True
            except FarmError as e:
                return say(f"skipping {s.name}: {e}")
            errors = 0
            while True:
                with lock:
                    j = None if too_slow(s, servers, len(todo)) else next((j for j in todo if j.frames <= s.max_frames and (j.name, s.name) not in failed_on), None)
                    if j:
                        todo.remove(j)
                        busy[0] += 1
                    elif not busy[0]:
                        return
                if not j:
                    time.sleep(1)
                    continue
                t = time.time()
                try:
                    j.decode(home, j.sample(s, packs[j.name]))
                    errors = 0
                    say(s.name, j.name, f"{time.time() - t:.0f} s")
                except (RuntimeError, OSError) as e:
                    errors += 1
                    say(s.name, j.name, "FAILED", e)
                    gone = not s.up()
                    with lock:
                        if not gone:
                            failed_on.add((j.name, s.name))  # another PC gets the next try
                        todo.append(j)
                finally:
                    with lock:
                        busy[0] -= 1
                if errors and gone and s.w.get("ssh"):
                    s.alive = False
                    say(f"{s.name} is gone, waiting for it")
                    if not back(s):
                        return
                    s.alive = True
                    say(f"{s.name} is back")
                if errors >= MAX_ERRORS:
                    s.alive = False
                    return say(f"{s.name} failed {MAX_ERRORS} times in a row, no more jobs for it")

        T = [threading.Thread(target=work, args=(s,)) for s in servers if s.w.get("sample", True)]
        [t.start() for t in T]
        [t.join() for t in T]
        left = [j.name for j in todo]
        if left:
            raise FarmError(f"not finished: {', '.join(left)}. Finished jobs are kept, run gen again after fixing the cause")
        say("all done")
    finally:
        [s.close() for s in servers]


def too_slow(s, servers, waiting):
    """True when the faster servers finish all waiting jobs before this one would finish a single job."""
    faster = sum(o.speed for o in servers if o.alive and o.speed > s.speed)
    return faster > 0 and (waiting + 1) / faster < 1 / s.speed


def wait_up(s, limit):
    end = time.time() + limit
    while not s.up():
        if s.tunnel and s.tunnel.poll() is not None:
            raise FarmError(f"{s.name}: the SSH connection ended, see its log in the log folder")
        if time.time() > end:
            raise FarmError(f"{s.name}: no answer from {s.url}")
        time.sleep(2)
