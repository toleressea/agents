# /// script
# requires-python = ">=3.11"
# dependencies = ["av>=14", "numpy>=2", "opencv-python-headless>=4.10", "pillow>=11"]
# ///
"""Makes short test films, edits them and checks the result. Run with: uv run test_fanedit.py [case ...]

The cases run one after another. Do not start several at once on a PC that someone is using.
"""
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
CASES = {
    "hevc10": ["-c:v", "libx265", "-pix_fmt", "yuv420p10le", "-x265-params", "keyint=24:open-gop=0:log-level=error"],
    "hevc-open": ["-c:v", "libx265", "-pix_fmt", "yuv420p", "-x265-params", "keyint=24:open-gop=1:scenecut=0:ref=4:log-level=error"],
    "h264": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "24", "-bf", "3", "-refs", "5"],
    "h264-open": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-x264-params", "open-gop=1:keyint=24:bframes=3"],
}
EDITS = """
[encode]
crf = 12
preset = "ultrafast"
[[edit]]
name = "blurred"
shots = [1]
op = "blur"
[[edit]]
name = "boxed"
frames = [130, 150]
op = "fill"
box = [100, 100, 400, 300]
[[edit]]
name = "card"
time = ["0:08", "0:09"]
op = "card"
text = "A test card."
[[edit]]
name = "end"
frames = [270, 288]
op = "blur"
"""


def sh(*c, ok=True):
    p = subprocess.run([str(x) for x in c], capture_output=True, text=True)
    if ok and p.returncode:
        raise SystemExit(f"FAILED {' '.join(map(str, c))[:300]}\n{p.stdout[-1500:]}\n{p.stderr[-1500:]}")
    return p


def film(path, args, text=""):
    """12 s at 23.976 fps: three scenes with black bars, two sound tracks, subtitles and chapters."""
    d = path.parent
    (d / "s.srt").write_text("1\n00:00:01,000 --> 00:00:03,000\nHello\n\n2\n00:00:03,500 --> 00:00:05,000\nAcross the cut\n")
    (d / "c.txt").write_text(";FFMETADATA1\ntitle=Test\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=6000\ntitle=One\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=6000\nEND=12000\ntitle=Two\n")
    src = lambda s: f"{s}=s=1280x540:r=24000/1001:d=4.004"
    sh("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", src("testsrc2"), "-f", "lavfi", "-i", src("mandelbrot").replace(":d=4.004", ""), "-f", "lavfi", "-i", src("smptebars"),
        "-f", "lavfi", "-i", "sine=440:d=12", "-f", "lavfi", "-i", "sine=880:d=12", "-i", d / "s.srt", "-i", d / "c.txt",
        "-filter_complex", f"[1:v]trim=end_frame=96,setpts=PTS-STARTPTS[m];[0:v][m][2:v]concat=n=3,noise=alls=6:allf=t,{text}pad=1280:720:0:90[v]", "-map", "[v]", "-map", "3:a", "-map", "4:a", "-map", "5:s",
        "-map_metadata", "6", "-map_chapters", "6", "-metadata:s:a:0", "title=Main", "-metadata:s:a:0", "language=eng", "-metadata:s:a:1", "title=Commentary", "-metadata:s:a:1", "language=fra",
        "-c:a", "ac3", "-c:s", "srt", *args, "-frames:v", "288", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", path)


class FakeComfy(BaseHTTPRequestHandler):
    """Stands in for ComfyUI: stores uploads and answers the three kinds of job with a blue area in the mask."""

    def log_message(self, *a):
        pass

    def reply(self, data):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        st, u = self.server.state, urllib.parse.urlparse(self.path)
        if u.path.startswith("/history/"):
            return self.reply(st["done"])
        self.reply(st["files"][urllib.parse.parse_qs(u.query)["filename"][0]] if u.path == "/view" else {})

    def do_POST(self):
        st, body = self.server.state, self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/upload/image":
            head, data = body.split(b"application/octet-stream\r\n\r\n", 1)
            st["files"][re.search(rb'filename="([^"]+)"', head)[1].decode()] = data.rsplit(b"\r\n--", 1)[0]
            return self.reply({})
        if self.path == "/free":
            return self.reply({})
        g = {v["class_type"]: v["inputs"] for v in json.loads(body)["prompt"].values()}
        job, out, status = f"j{len(st['done'])}", {}, "success"
        if "KSampler" in g:
            st["samples"] += 1
            assert g["KSampler"]["denoise"] == 0.88 and g["KSampler"]["steps"] == 5
            if st["broken"]:
                status = "error"
            st["files"][g["FanEditSave"]["name"]] = st["files"][g["FanEditLoad"]["name"]]
        elif "FanEditSave" in g:
            assert g["WanVaceToVideo"]["length"] % 4 == 1 and "reference_image" in g["WanVaceToVideo"]
            data = st["files"][g["FanEditFrames"]["name"]]
            z = np.load(io.BytesIO(data))
            cloth = np.median(z["ini"][z["msk"] > 0], 0)
            assert "LatentConcat" in g and np.abs(cloth - (20, 30, 200)).max() < 30, f"wrong start picture: {cloth}"
            st["files"][g["FanEditSave"]["name"]] = data
        else:
            z = np.load(io.BytesIO(st["files"][g["FanEditLoad"]["name"]]))
            images = []
            for i, (c, m) in enumerate(zip(z["ctl"], z["msk"])):
                c = c[..., ::-1].copy()
                c[m > 0] = (200, 60, 30)
                st["files"][f"{job}_{i:05d}.png"] = cv2.imencode(".png", c)[1].tobytes()
                images.append(dict(filename=f"{job}_{i:05d}.png", subfolder="", type="output"))
            out = {"13": {"images": images}}
        st["done"][job] = {"status": {"status_str": status, "messages": []}, "outputs": out}
        self.reply({"prompt_id": job})


GEN = """
[generate]
long_side = 416
short_side = 240
[look.blue]
prompt = "a blue coat"
ref = "ref.png"
fabric = "#141ec8"
[[edit]]
name = "coat"
frames = [10, 40]
op = "replace"
mask = "body"
look = "blue"
[[edit]]
name = "coat2"
frames = [50, 60]
op = "replace"
mask = "body"
look = "blue"
[[edit]]
name = "gone"
frames = [84, 94]
op = "replace"
mask = "body"
picture = 20
[[edit]]
name = "soft"
frames = [62, 80]
op = "blur"
mask = "body"
[[edit]]
name = "sub"
frames = [100, 130]
op = "blur"
keep_text = [330, 350, 630, 420]
"""


def case_gen(root):
    """Tracked masks, kept subtitles and generated content, shared between a good and a broken server."""
    d = root / "gen"
    p = d / "project"
    (p / "masks").mkdir(parents=True)
    film(d / "film.mkv", CASES["h264"], text="drawbox=x=540:y=410:w=200:h=30:c=white:t=fill:enable='between(n,105,125)',")
    tool = lambda *a, ok=True: sh(sys.executable, HERE / "fanedit.py", "-p", p, *a, ok=ok)
    (p / "edit.toml").write_text(f"[film]\npath = '{d / 'film.mkv'}'\n[encode]\ncrf = 12\npreset = 'ultrafast'\n" + GEN)
    m = np.zeros((720, 1280), np.uint8)
    cv2.ellipse(m, (600, 380), (120, 180), 0, 0, 360, 1, -1)
    bar = np.zeros_like(m)  # stands for a chain in front of the coat
    bar[340:420, 500:530] = 1
    np.savez_compressed(p / "masks" / "body.npz", a=0, shape=m.shape, bits=np.stack([np.packbits(m)] * 100), front=np.stack([np.packbits(bar)] * 100))
    cv2.imwrite(str(p / "ref.png"), np.full((300, 100, 3), (200, 60, 30), np.uint8))
    S, toml = [], ""
    for k, broken in enumerate((False, True)):
        s = ThreadingHTTPServer(("127.0.0.1", 0), FakeComfy)
        s.state = dict(files={}, done={}, samples=0, broken=broken)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        toml += f'[workers.pc{k}]\nurl = "http://127.0.0.1:{s.server_port}"\nencode = {str(not broken).lower()}\n'
        S.append(s)
    (d / "w.toml").write_text(toml)
    tool("index")
    out = tool("gen", "--workers", d / "w.toml").stdout
    assert "all done" in out and S[0].state["samples"] == 2, out
    assert "2 already done" in tool("gen", "--workers", d / "w.toml").stdout
    # another seed makes a new version, and the old one comes back without rendering
    settings, key = (p / "edit.toml").read_text(), lambda g="coat2": json.loads((p / "gen" / g / "meta.json").read_text())["key"]
    first = key()
    (p / "edit.toml").write_text(settings.replace('name = "coat2"', 'name = "coat2"\nseed = 8'))
    tool("gen", "--workers", d / "w.toml")
    assert S[0].state["samples"] == 3 and key() != first and (p / "gen" / "coat2" / "old" / first / "out" / "00000.png").exists()
    (p / "edit.toml").write_text(settings.replace('name = "coat2"', f'name = "coat2"\nversion = "{first}"'))
    assert "stays at version" in tool("gen", "--workers", d / "w.toml").stdout
    tool("review", "coat2")
    (p / "edit.toml").write_text(settings)
    assert "2 already done" in tool("gen", "--workers", d / "w.toml").stdout and key() == first and S[0].state["samples"] == 3
    tool("gen", "--looks", "blue", "--workers", d / "w.toml")
    assert (p / "samples" / "looks.jpg").exists()
    tool("preview", "coat")
    assert tool("preview", "coat", "--set", "strenght=1", ok=False).returncode, "a misspelled setting must be refused"
    tool("review", "coat")
    assert len(list((p / "review" / "coat").glob("all_*.jpg"))) == 2, "the review sheets do not show all 30 frames"
    tool("render")
    tool("assemble", d / "out.mkv")
    v = tool("verify", d / "out.mkv", ok=False)
    assert v.returncode == 0, v.stdout + v.stderr
    check_jumps(d / "out.mkv")
    r = lambda f, i: np.frombuffer(sh_raw("ffmpeg", "-v", "error", "-i", f, "-vf", f"select=eq(n\\,{i})", "-frames:v", "1", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"), np.uint8).reshape(720, 1280, 3).astype(int)
    a, b = r(d / "film.mkv", 20), r(d / "out.mkv", 20)
    assert np.abs(b[380, 600] - (200, 60, 30)).max() < 25, f"the new content has the wrong color: {b[380, 600]}"
    assert np.abs(a[380, 515] - b[380, 515]).max() < 25, "a part in front of the new content was painted over"
    assert np.abs(a[:, :350] - b[:, :350]).mean() < 6, "the picture outside the mask changed"
    a, b, still = r(d / "film.mkv", 88), r(d / "out.mkv", 88), r(d / "film.mkv", 20)
    area = np.s_[300:460, 540:660]
    assert np.abs(b[area] - still[area]).mean() < np.abs(a[area] - still[area]).mean() / 3, "the still background is not in the picture"
    a, b = r(d / "film.mkv", 115), r(d / "out.mkv", 115)
    assert b[515, 640].min() > 225, f"the subtitle was lost: {b[515, 640]}"
    assert np.abs(np.diff(b[200:400], axis=1)).mean() < np.abs(np.diff(a[200:400], axis=1)).mean() / 2, "the picture is not blurred"
    print("ok gen", flush=True)


REMOVE = """
[encode]
crf = 12
preset = "ultrafast"
[[edit]]
name = "dance"
frames = [100, 180]
op = "remove"
transition = "wipe-up"
transition_frames = 12
[[edit]]
name = "unneeded"
frames = [120, 130]
op = "blur"
[[edit]]
name = "short"
frames = [230, 250]
op = "remove"
"""


def case_remove(root):
    """Two scenes less, one with a wipe. Sound, subtitles and chapters must follow."""
    d = root / "remove"
    d.mkdir()
    film(d / "film.mkv", CASES["hevc-open"])
    tool = lambda *a, ok=True: sh(sys.executable, HERE / "fanedit.py", "-p", d / "project", *a, ok=ok)
    tool("init", d / "film.mkv")
    with open(d / "project" / "edit.toml", "a") as f:
        f.write(REMOVE)
    tool("index")
    plan = tool("plan").stdout
    assert "removes 2 scenes, 112 frames" in plan and "unneeded" not in plan, plan
    tool("preview", "dance")
    tool("render")
    tool("assemble", d / "out.mkv")
    v = tool("verify", d / "out.mkv", ok=False)
    assert v.returncode == 0, v.stdout + v.stderr
    check_jumps(d / "out.mkv")
    info = json.loads(sh("ffprobe", "-v", "error", "-show_packets", "-show_chapters", "-select_streams", "s:0", "-of", "json", d / "out.mkv").stdout)
    join = 100 * 1001 / 24000 - 0.25  # the sound changes in the middle of the wipe
    p = info["packets"][-1]
    assert len(info["packets"]) == 2 and abs(float(p["pts_time"]) + float(p["duration_time"]) - join) < 0.01, info["packets"]
    assert abs(float(info["chapters"][1]["start_time"]) - join) < 0.01, info["chapters"]
    # an uncut film must not pass
    assert tool("verify", d / "film.mkv", ok=False).returncode == 1
    print("ok remove", flush=True)


def check_jumps(path):
    """Jumps back and forth with one decoder, like a viewer does, and compares with normal playback."""
    import av

    gray = lambda f: f.to_ndarray(format="gray")[::4, ::4].astype(int)
    with av.open(str(path)) as c:
        want = {f.pts: gray(f) for f in c.decode(video=0)}
        times = sorted(want)
        for i in [i % len(times) for i in (150, 60, 250, 110, 20, 200, 135, 280, 5)]:
            c.seek(times[i], stream=c.streams.video[0])
            for n, f in enumerate(c.decode(video=0)):
                assert np.abs(gray(f) - want[f.pts]).max() == 0, f"broken picture after a jump to frame {i}"
                if n > 30:
                    break


def sh_raw(*c):
    return subprocess.run([str(x) for x in c], capture_output=True, check=True).stdout


def amd_entries():
    """Entries in the AMD driver list that killed programs leave behind, or 0 on other PCs."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\AMD\HKIDs") as k:
            return winreg.QueryInfoKey(k)[1]
    except (ImportError, OSError):
        return 0


def case(name, root):
    d = root / name
    d.mkdir()
    film(d / "film.mkv", CASES[name])
    tool = lambda *a, ok=True: sh(sys.executable, HERE / "fanedit.py", "-p", d / "project", *a, ok=ok)
    tool("init", d / "film.mkv")
    with open(d / "project" / "edit.toml", "a") as f:
        f.write(EDITS)
    index = tool("index").stdout
    assert '"shots": 3' in index, index
    tool("sheet")
    plan = tool("plan").stdout
    assert "4 ranges" in plan and ("encode 2 parts" in plan or name == "h264-open"), plan
    tool("preview", "card")
    tool("render")
    assert tool("render").stdout.count("already done") >= 1, "finished parts were encoded again"
    tool("assemble", d / "out.mkv")
    assert tool("assemble", d / "out.mkv", ok=False).returncode, "an existing file must not be replaced"
    v = tool("verify", d / "out.mkv", ok=False)
    assert v.returncode == 0, v.stdout + v.stderr
    check_jumps(d / "out.mkv")
    # the check itself must notice a film without edits
    v = tool("verify", d / "film.mkv", ok=False)
    assert v.returncode == 1 and "FAIL edited parts" in v.stdout, v.stdout + v.stderr
    print("ok", name, "|", next(l for l in plan.splitlines() if "ranges" in l), flush=True)


if __name__ == "__main__":
    root, before = Path(tempfile.mkdtemp(prefix="fanedit-")), amd_entries()
    try:
        for n in sys.argv[1:] or [*CASES, "gen", "remove"]:
            {"gen": case_gen, "remove": case_remove}[n](root) if n in ("gen", "remove") else case(n, root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    left = amd_entries() - before
    assert left < 10, f"{left} ffmpeg processes were not closed normally"
