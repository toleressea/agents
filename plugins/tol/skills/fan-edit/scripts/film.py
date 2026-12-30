"""Reads a film and its project file, and builds the frame index. Frame numbers are always display order, from 0."""
import json, os, re, subprocess, tomllib
from pathlib import Path

import numpy as np

PROXY_W = 960  # boxes and points in edit.toml use the pixels of this small copy
PROXY_FPS = 25  # the small copy has a fixed rate, so frame number and time convert exactly


class EditError(Exception):
    """A problem the operator can fix. Shown without a traceback."""


def run(*cmd):
    p = subprocess.run([str(c) for c in cmd], capture_output=True)
    if p.returncode:
        raise EditError(f"{cmd[0]} failed: {p.stderr.decode(errors='replace')[-800:]}")
    return p.stdout


def check_keys(table, known, where):
    """A misspelled setting would be ignored without a word, so it is an error."""
    bad = sorted(set(table) - set(known))
    if bad:
        raise EditError(f"{where}: unknown setting {', '.join(bad)}. Known: {', '.join(sorted(known))}")


EDIT_KEYS = {"name", "shots", "frames", "time", "op", "mask", "box", "join", "edge", "strength", "color", "fade", "keep_text", "text_min",
    "cards", "text", "text_size", "text_y", "font", "look", "scene", "ref", "size", "fabric", "start", "light", "seed", "version", "picture", "transition", "transition_frames"}


def gen_folder(film, e):
    """Folder with the generated pictures of a replace edit: the newest ones, or the version the edit asks for."""
    g = film.dir / "gen" / e["name"]
    old = g / "old" / str(e.get("version"))
    return old if old.exists() else g


def seconds(v):
    if isinstance(v, (int, float)):
        return float(v)
    t = 0.0
    for part in v.split(":"):
        t = t * 60 + float(part)
    return t


def read_raw(path, start, count, size, vf=None, pix_fmt="yuv420p10le", hwaccel=None):
    """Yields `count` raw frames of `size` bytes from time `start`. Fails if any frame is missing."""
    cmd = ["ffmpeg", "-v", "error"] + (["-hwaccel", hwaccel] if hwaccel else [])
    cmd += ["-ss", f"{max(start, 0):.6f}", "-i", str(path), "-map", "0:v:0", "-frames:v", str(count), "-fps_mode", "passthrough"]
    cmd += (["-vf", vf] if vf else []) + ["-pix_fmt", pix_fmt, "-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    try:
        for i in range(count):
            r = p.stdout.read(size)
            if len(r) != size:
                raise EditError(f"{Path(path).name}: got {i} of {count} frames from {start:.3f} s")
            yield r
    finally:
        # never kill ffmpeg: on Windows each killed process stays in an AMD driver list and slows other programs.
        # with the pipe closed it stops by itself
        p.stdout.close()
        p.wait()


def nal_type(codec, first_byte):
    return first_byte & 31 if codec == "h264" else first_byte >> 1 & 63


def nal_types(codec, data):
    """Types of the length-prefixed units in one packet."""
    out, i = [], 0
    while i + 4 < len(data):
        out.append(nal_type(codec, data[i + 4]))
        i += 4 + int.from_bytes(data[i : i + 4], "big")
    return out


# keyframe types where copying can resume after a new part: IDR for H.264, IDR/BLA/CRA for HEVC
RESUME_TYPES = {"h264": {5}, "hevc": set(range(16, 22))}


class Film:
    def __init__(self, project):
        self.dir = Path(project).resolve()
        f = self.dir / "edit.toml"
        if not f.exists():
            raise EditError(f"no edit.toml in {self.dir}")
        self.cfg = tomllib.loads(f.read_text(encoding="utf-8"))
        self.path = Path(os.path.expanduser(self.cfg["film"]["path"]))
        if not self.path.exists():
            raise EditError(f"film not found: {self.path}")
        self.work = self.dir / "work"
        self.work.mkdir(exist_ok=True)
        self.hwaccel = self.cfg["film"].get("hwaccel") or None
        self._load()

    # --- index ---------------------------------------------------------------
    def _load(self):
        m = self.work / "index.json"
        self.ready = m.exists()
        if not self.ready:
            return
        d = json.loads(m.read_text(encoding="utf-8"))
        st = self.path.stat()
        if [st.st_size, int(st.st_mtime)] != d["stamp"]:
            raise EditError("the film file changed since the index was made: delete work/index.json and run index again")
        self.meta = d
        self.W, self.H, self.codec = d["width"], d["height"], d["codec"]
        self.fps = d["fps"][0] / d["fps"][1]
        z = np.load(self.work / "index.npz")
        self.pts = z["pts"]  # display order, in time base units
        # frames where a new part may start, the time of the keyframe packet that it replaces first, and frames where it may end
        self.starts, self.start_keys, self.ends = z["starts"], z["start_keys"], z["ends"]
        self.first, self.last = d["range"]
        self.active = [int(v) for v in self.cfg["film"].get("active", d["active"])]  # x0, y0, x1, y1
        s = self.work / "shots.json"
        self.shots = json.loads(s.read_text()) if s.exists() else []

    def time(self, i):
        """Seconds from the start of the file, a little before frame i, so a seek lands on it."""
        num, den = self.meta["time_base"]
        return float(self.pts[i]) * num / den - self.meta["start_time"] - 0.3 / self.fps

    def frames(self, a, b, vf=None, pix_fmt="yuv420p10le", size=None):
        return read_raw(self.path, self.time(a), b - a, size or self.W * self.H * 3, vf, pix_fmt, self.hwaccel)

    def crop_frames(self, a, b, crop, w, h):
        """RGB frames of one crop x, y, w, h, scaled to w x h."""
        x, y, cw, ch = crop
        mat = ":in_color_matrix=bt709" if self.meta["color"].get("color_space") in ("bt709", None) else ""
        for r in self.frames(a, b, f"crop={cw}:{ch}:{x}:{y},scale={w}:{h}:flags=area{mat}", "rgb24", w * h * 3):
            yield np.frombuffer(r, np.uint8).reshape(h, w, 3)

    def proxy(self, a, b):
        """Small BGR frames a..b-1 for looking at."""
        h = self.meta["proxy_height"]
        if a < self.first or b > self.last:
            raise EditError(f"frames {a}-{b} are outside the indexed range {self.first}-{self.last}")
        for r in read_raw(self.work / "proxy.mkv", (a - self.first - 0.3) / PROXY_FPS, b - a, PROXY_W * h * 3, None, "bgr24"):
            yield np.frombuffer(r, np.uint8).reshape(h, PROXY_W, 3).copy()

    def index(self):
        import av

        info = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", self.path))
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        self._supported(v)
        c = av.open(str(self.path))
        s = c.streams.video[0]
        if s.codec_context.extradata[:3] in (b"\0\0\1", b"\0\0\0"):
            raise EditError("this container is not supported for splicing. Remux it first: ffmpeg -i film.ts -map 0 -c copy film.mkv")
        pts, key, resume = [], [], []
        for p in c.demux(s):
            if p.size and p.pts is not None:
                pts.append(p.pts)
                key.append(bool(p.is_keyframe))
                resume.append(key[-1] and bool(RESUME_TYPES[v["codec_name"]] & set(nal_types(v["codec_name"], bytes(p)))))
        time_base = [s.time_base.numerator, s.time_base.denominator]
        c.close()
        pts, key, resume = np.array(pts, np.int64), np.array(key), np.array(resume)
        order = np.argsort(pts)
        shown = pts[order]
        if (np.diff(shown) <= 0).any():
            raise EditError("the film has duplicate frame times")
        # frames shown before a keyframe can be stored after it, and they depend on it. A part takes over from the
        # first of them, and when copying resumes at such a keyframe, the part has already drawn them
        first = np.minimum.accumulate(pts[::-1])[::-1]
        before = np.r_[np.iinfo(np.int64).min, np.maximum.accumulate(pts)[:-1]]
        cut = key & (before < first)
        self.starts, self.start_keys = np.searchsorted(shown, first[cut]), pts[cut]
        self.ends = np.searchsorted(shown, pts[resume & (before < pts)])
        num, den = map(int, v["avg_frame_rate"].split("/"))
        self.meta = dict(codec=v["codec_name"], width=v["width"], height=v["height"], fps=[num, den], pix_fmt=v["pix_fmt"], level=v.get("level"),
            color={k: v.get(k) for k in ("color_range", "color_space", "color_primaries", "color_transfer", "chroma_location")}, sar=v.get("sample_aspect_ratio"),
            time_base=time_base, start_time=float(info["format"].get("start_time", 0)),
            stamp=[self.path.stat().st_size, int(self.path.stat().st_mtime)])
        self.W, self.H, self.fps, self.pts = v["width"], v["height"], num / den, shown
        r = self.cfg["film"].get("range")
        self.first, self.last = (self.at(r[0]), self.at(r[1])) if r else (0, len(pts))
        self.meta.update(range=[self.first, self.last], proxy_height=round(PROXY_W * self.H / self.W / 2) * 2)
        self._proxy()
        self.active = self.meta["active"] = self._active()
        np.savez(self.work / "index.npz", pts=self.pts, starts=self.starts, start_keys=self.start_keys, ends=self.ends)
        self.shots = self._shots()
        (self.work / "shots.json").write_text(json.dumps(self.shots))
        (self.work / "index.json").write_text(json.dumps(self.meta, indent=1))
        gaps = np.diff(self.ends)
        return dict(frames=len(pts), indexed=[self.first, self.last], shots=len(self.shots), picture_area=self.active,
            splice_points=len(self.ends), longest_gap_s=round(float(gaps.max()) / self.fps, 1) if len(gaps) else None)

    @staticmethod
    def _supported(v):
        bad = []
        if v["codec_name"] not in RESUME_TYPES:
            bad.append(f"codec {v['codec_name']} (only H.264 and HEVC)")
        if v.get("pix_fmt") not in ("yuv420p", "yuv420p10le"):
            bad.append(f"pixel format {v.get('pix_fmt')}")
        if v.get("color_transfer") in ("smpte2084", "arib-std-b67") or any("DOVI" in d.get("side_data_type", "") for d in v.get("side_data_list", [])):
            bad.append("HDR or Dolby Vision (only SDR is tested)")
        if v.get("field_order", "progressive") not in ("progressive", "unknown"):
            bad.append("interlaced video")
        if bad:
            raise EditError("this film is not supported yet: " + ", ".join(bad))

    def _active(self):
        """Finds the picture inside black bars, from the 8 brightest of 200 frames."""
        top = np.zeros((self.H, self.W), np.uint16)
        step = max(1, (self.last - self.first) // 200)
        light = [(float(f.mean()), i) for i, f in zip(range(self.first, self.last), self.proxy(self.first, self.last)) if i % step == 0]
        for _, i in sorted(light)[-8:]:
            (y,) = self.frames(i, i + 1)
            y = np.frombuffer(y, np.uint16)[: self.W * self.H].reshape(self.H, self.W)
            top = np.maximum(top, y)
        r, c = np.flatnonzero((top > 100).mean(1) > 0.2), np.flatnonzero((top > 100).mean(0) > 0.2)
        if not len(r) or not len(c):
            return [0, 0, self.W, self.H]
        even = lambda lo, hi: [int(lo) // 2 * 2, (int(hi) + 2) // 2 * 2]
        (y0, y1), (x0, x1) = even(r[0], r[-1]), even(c[0], c[-1])
        return [x0, y0, min(x1, self.W), min(y1, self.H)]

    def _proxy(self):
        n, tmp = self.last - self.first, self.work / "proxy.tmp.mkv"
        cmd = ["ffmpeg", "-v", "error", "-y"] + (["-hwaccel", self.hwaccel] if self.hwaccel else [])
        cmd += ["-ss", f"{max(self.time(self.first), 0):.6f}", "-i", self.path, "-map", "0:v:0", "-frames:v", n]
        run(*cmd, "-vf", f"scale={PROXY_W}:{self.meta['proxy_height']}:flags=area,setpts=N/{PROXY_FPS}/TB", "-r", PROXY_FPS,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-g", "12", "-bf", "0", "-pix_fmt", "yuv420p", tmp)
        got = int(run("ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", tmp).split()[0].strip(b","))
        if got != n:
            raise EditError(f"the small copy has {got} frames, expected {n}")
        os.replace(tmp, self.work / "proxy.mkv")

    def _shots(self):
        """Shot list from color histogram and pixel change. Very short flashes can be missed, so check the edges by eye."""
        import cv2

        prev, d = None, []
        for f in self.proxy(self.first, self.last):
            s = cv2.resize(f, (96, 54), interpolation=cv2.INTER_AREA)
            h = cv2.calcHist([cv2.cvtColor(s, cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [8, 4, 8], [0, 180, 0, 256, 0, 256]).ravel()
            h, g = h / h.sum(), s.astype(np.float32)
            d.append(0 if prev is None else float(np.abs(h - prev[0]).sum() * 25 + np.abs(g - prev[1]).mean()))
            prev = h, g
        d, cuts = np.array(d), [0]
        for i in range(1, len(d)):
            near = np.r_[d[max(0, i - 6) : i], d[i + 1 : i + 7]]
            if len(near) and d[i] > 14 and d[i] > 2.5 * np.median(near) + 6 and d[i] >= near.max() and i - cuts[-1] > 3:
                cuts.append(i)
        return [[a + self.first, b + self.first] for a, b in zip(cuts, cuts[1:] + [len(d)])]

    # --- edits ---------------------------------------------------------------
    def at(self, v):
        """Frame number for a time such as "0:18:20.5"."""
        num, den = self.meta["time_base"]
        t = (seconds(v) + self.meta["start_time"]) * den / num
        return int(np.searchsorted(self.pts, t - 0.5 * den / num / self.fps))

    def edits(self):
        """Every edit as {name, a, b, ...}, one entry per frame range, b not included."""
        out, names = [], set()
        for e in self.cfg.get("edit", []):
            n = e.get("name")
            if not n or not re.fullmatch(r"[\w-]+", n) or n in names:
                raise EditError(f"each edit needs its own name made of letters, digits, - and _: {n!r}")
            names.add(n)
            check_keys(e, EDIT_KEYS, n)
            if len([k for k in ("shots", "frames", "time") if k in e]) != 1:
                raise EditError(f"{n}: give exactly one of shots, frames or time")
            if "shots" in e:
                try:
                    R = [self.shots[i] for i in e["shots"]]
                except IndexError:
                    raise EditError(f"{n}: shot number too high, the film has {len(self.shots)}") from None
            elif "frames" in e:
                R = e["frames"] if isinstance(e["frames"][0], list) else [e["frames"]]
            else:
                R = [[self.at(t) for t in e["time"]]]
            for a, b in R:
                if not self.first <= a < b <= self.last:
                    raise EditError(f"{n}: frames {a}-{b} are empty or outside {self.first}-{self.last}")
                out.append({**e, "a": int(a), "b": int(b)})
        return out
