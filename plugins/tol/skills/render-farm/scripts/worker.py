"""Sets up and controls helper PCs through a few fixed actions. Never run other commands on somebody else's PC.

  python worker.py probe <user@pc> [--key FILE]                      reads the hardware, changes nothing
  python worker.py add <name> <user@pc> <folder> [--key FILE] [--encode]
                                                                     writes the config entry, then setup and measure
  python worker.py setup <name>                                      installs. Run it again after any interruption
  python worker.py measure <name> [--frames 17 37 81]                seconds per step, writes speed and max_frames
  python worker.py status | test | stop <name>
  python worker.py remove <name> --yes                               stops our programs and deletes the folder
"""
import argparse
import base64
import io
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from pathlib import Path

from farm import CONFIG, FarmError, Server, node, ssh, wait_up, worker_command

COMFY = Path(__file__).resolve().parent.parent / "comfy"
PROBE = """
"PC: $env:COMPUTERNAME, logged in as $(whoami)"
Get-CimInstance Win32_VideoController | % {"GPU: $($_.Name), driver $($_.DriverVersion)"}
if(Get-Command nvidia-smi -ErrorAction SilentlyContinue){nvidia-smi --query-gpu=name,memory.total --format=csv,noheader}
$o=Get-CimInstance Win32_OperatingSystem; "RAM: {0:N0} GB, {1:N0} GB free" -f ($o.TotalVisibleMemorySize/1MB),($o.FreePhysicalMemory/1MB)
Get-PSDrive -PSProvider FileSystem | ? Free | % {"disk $($_.Name): {0:N0} GB free" -f ($_.Free/1GB)}
Get-PhysicalDisk | % {"  $($_.FriendlyName), $($_.MediaType)"}
"""


def remote(w, command, data=None):
    """Runs one command and prints its output while it runs."""
    p = subprocess.Popen(ssh(w) + [w["ssh"], command], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if data:
        p.stdin.write(data)
    p.stdin.close()
    for line in p.stdout:
        line = line.decode("utf-8", "replace").rstrip()
        if line and not line.startswith(("#< CLIXML", "<Objs")):
            print(" ", line, flush=True)
    return p.wait()


def powershell(script):
    text = "$ProgressPreference='SilentlyContinue'\n" + script
    return "powershell -NoProfile -OutputFormat Text -EncodedCommand " + base64.b64encode(text.encode("utf-16-le")).decode()


def entry(name):
    path = CONFIG.expanduser()
    W = tomllib.loads(path.read_text(encoding="utf-8")).get("workers", {}) if path.exists() else {}
    if name not in W or not W[name].get("folder") or not W[name].get("ssh"):
        raise FarmError(f"no helper {name} with ssh and folder in {path}")
    return W[name]


def save(name, **values):
    """Changes single values of one [workers] table and keeps the rest of the file as it is."""
    path = CONFIG.expanduser()
    head, table, rest = re.split(rf"(?m)^(\[workers\.{re.escape(name)}\]\s*$)", path.read_text(encoding="utf-8"), maxsplit=1)
    body, end, after = re.match(r"(?s)(.*?)((?=^\[)|\Z)(.*)", rest, re.M).groups()
    for k, v in values.items():
        line, n = f"{k} = {v}", 0
        body, n = re.subn(rf"(?m)^{k} *=.*$", line, body)
        body = body if n else body.rstrip("\n") + f"\n{line}\n" + ("\n" if after else "")
    path.write_text(head + table + body + after, encoding="utf-8")


def cmd_add(a):
    path = CONFIG.expanduser()
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    W = tomllib.loads(old).get("workers", {})
    if a.name in W:
        raise FarmError(f"{a.name} is already in {path}. Use setup to continue an installation")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", a.name):
        raise FarmError("the name may only contain letters, digits, - and _")
    w = dict(ssh=a.host, folder=a.folder, key=a.key)
    worker_command(w, "status")  # refuses an unsafe folder before anything is written
    port = max([v.get("local_port", 8200) for v in W.values() if isinstance(v, dict)] + [8200]) + 1
    lines = [f"[workers.{a.name}]", f'ssh = "{a.host}"', f"folder = '{a.folder}'", f"local_port = {port}"]
    lines += [f"key = '{a.key}'"] if a.key else []
    lines += ["encode = true"] if a.encode else []
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(old.rstrip("\n") + ("\n\n" if old.strip() else "") + "\n".join(lines) + "\n", encoding="utf-8")
    cmd_setup(a)
    a.frames = [17, 37, 81]
    cmd_measure(a)


def cmd_setup(a):
    w = entry(a.name)
    f = w["folder"]
    # a folder with other things in it is never touched
    check = f"if((Test-Path '{f}') -and -not (Test-Path '{f}\\worker.ps1') -and (Get-ChildItem '{f}' -Force)){{'refused: {f} exists and is not a farm folder'; exit 3}}; New-Item -ItemType Directory -Force '{f}' | Out-Null"
    if remote(w, powershell(check)):
        raise FarmError(f"{a.name}: the folder could not be prepared")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for n in ("worker.ps1", "gpu_test.py", "farm_nodes.py", "requirements.txt"):
            t.add(COMFY / n, n)
    if remote(w, f'cmd /c "tar xf - -C "{f}""', buf.getvalue()):
        raise FarmError(f"{a.name}: the files could not be copied")
    more = (" -Encoder" if w.get("encode") else "") + (f" -Torch {w['torch']}" if w.get("torch") else "")
    if remote(w, worker_command(w, "setup" + more)):
        raise FarmError(f"{a.name}: setup stopped. Run it again, finished steps are skipped")


def cmd_measure(a):
    """Time per sampling step for longer and longer clips, until the card's memory is full."""
    w = entry(a.name)
    s = Server(a.name, w, Path(tempfile.gettempdir()))
    try:
        wait_up(s, 300)
        timed(s, 17, 1)  # loads the model
        done, size = [], lambda k: (k - 1) // 4 + 1
        for n in sorted(a.frames):
            # attention grows with the square of the length. Much more than that means that the card's memory is full
            most = done[-1][1] * (size(n) / size(done[-1][0])) ** 2 * 1.3 if done else 600
            if done and most * 6 > 1800:
                print(f"{n} frames would take more than half an hour here, not measured")
                break
            try:
                one = timed(s, n, 1, 2 * most + 60)
                t = timed(s, n, 2, 3 * most + 60) - one
            except RuntimeError as e:
                print(f"{n} frames: failed, {e}")
                break
            print(f"{n} frames: {t:.1f} s per step", flush=True)
            if t > most:
                print(f"{n} frames do not fit into the card's memory")
                break
            done.append((n, t))
        if not done:
            raise FarmError(f"{a.name}: no clip could be sampled, see server.log in its folder")
        save(a.name, speed=round(10 / done[0][1], 2), max_frames=done[-1][0])
        print(f"saved: speed {10 / done[0][1]:.2f}, max_frames {done[-1][0]}")
    finally:
        s.close()


def timed(s, frames, steps, limit=600):
    g = {"1": node("UnetLoaderGGUF", unet_name="vace-Q5_K_M.gguf"), "2": node("LoraLoaderModelOnly", model=["1", 0], lora_name="lightx2v.safetensors", strength_model=1.0),
        "3": node("ModelSamplingSD3", model=["2", 0], shift=5.0), "4": node("FanEditTest", width=832, height=480, frames=frames),
        "5": node("KSampler", model=["3", 0], positive=["4", 0], negative=["4", 0], latent_image=["4", 1], seed=time.time_ns() % 2**32, steps=steps, cfg=1.0, sampler_name="euler", scheduler="simple", denoise=1.0),
        "6": node("FanEditSave", latent=["5", 0], name="measure.pt")}
    t = time.time()
    s.run(g, limit=limit)
    return time.time() - t


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("probe")
    c.add_argument("host")
    c.add_argument("--key")
    c = sub.add_parser("add")
    for n in ("name", "host", "folder"):
        c.add_argument(n)
    c.add_argument("--key")
    c.add_argument("--encode", action="store_true", help="this PC also gets the text model and prepares the jobs")
    for n in ("setup", "status", "test", "stop", "measure", "remove"):
        c = sub.add_parser(n)
        c.add_argument("name")
        if n == "measure":
            c.add_argument("--frames", type=int, nargs="+", default=[17, 37, 81])
        if n == "remove":
            c.add_argument("--yes", action="store_true")
    a = p.parse_args()
    try:
        if a.cmd == "probe":
            sys.exit(remote(dict(ssh=a.host, key=a.key), powershell(PROBE)))
        if a.cmd in ("add", "setup", "measure"):
            return {"add": cmd_add, "setup": cmd_setup, "measure": cmd_measure}[a.cmd](a)
        w = entry(a.name)
        sys.exit(remote(w, worker_command(w, a.cmd + (" -Yes" if a.cmd == "remove" and a.yes else ""))))
    except FarmError as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
