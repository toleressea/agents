# /// script
# requires-python = ">=3.11"
# dependencies = ["av>=14", "numpy>=2", "opencv-python-headless>=4.10", "pillow>=11"]
# ///
"""Fan edit tool. Run with: uv run fanedit.py -p <project folder> <command>"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

from film import PROXY_W, EditError, Film, gen_folder, run
from ops import edited, load_edits, planes
from remove import NEVER, chapters, check_joins, cuts, drop_args, kept, ms, mux_args, new_ms
from splice import splice

TEMPLATE = """[film]
path = '{film}'
# range = ["0:05:00", "0:40:00"]   # only index this part, for speed. Remove it to index the whole film

# [[edit]]
# name = "example"
# shots = [12, 13]        # or frames = [1000, 1100]  or time = ["0:10:00", "0:10:05"]
# op = "blur"             # blur, fill, card, replace, remove
"""


def stamp(film, a):
    """The mm:ss position of a frame, for labels."""
    t = (film.pts[a] - film.pts[0]) * film.meta["time_base"][0] / film.meta["time_base"][1]
    return f"{int(t) // 60}:{t % 60:04.1f}"


def grid(cells, cols, path):
    cells = cells + [np.zeros_like(cells[0])] * (-len(cells) % cols)
    cv2.imwrite(str(path), np.vstack([np.hstack(cells[i : i + cols]) for i in range(0, len(cells), cols)]), [1, 90])
    print(path)


def label(im, text, w):
    im = cv2.resize(im, (w, round(im.shape[0] * w / im.shape[1])), interpolation=cv2.INTER_AREA)
    for color, thick in (((0, 0, 0), 4), ((0, 255, 255), 1)):
        cv2.putText(im, text, (5, 18), 0, 0.5, color, thick, cv2.LINE_AA)
    return im


# --- looking -------------------------------------------------------------------
def cmd_init(args):
    d = Path(args.project)
    d.mkdir(parents=True, exist_ok=True)
    if (d / "edit.toml").exists():
        raise EditError("edit.toml already exists")
    (d / "edit.toml").write_text(TEMPLATE.format(film=Path(args.film).resolve()), encoding="utf-8")
    print(d / "edit.toml")


def cmd_index(film, args):
    print(json.dumps(film.index(), indent=1))


def cmd_sheet(film, args):
    """Contact sheets: the middle frame of every shot, or evenly spaced frames of one range."""
    out = film.work / "sheets"
    out.mkdir(exist_ok=True)
    if args.frames:
        a, b = args.frames
        want = {int(i): f"{i}" for i in np.linspace(a, b - 1, min(b - a, args.count)).astype(int)}
        cells = [label(f, want[i], 480) for i, f in zip(range(a, b), film.proxy(a, b)) if i in want]
        return grid(cells, 4, out / f"frames_{a}-{b}.jpg")
    n0, n1 = args.shots or (0, len(film.shots))
    S = film.shots[n0:n1]
    if not S:
        raise EditError("no shots in that range")
    want = {(a + b) // 2: k for k, (a, b) in enumerate(S, n0)}
    a, b = S[0][0], S[-1][1]
    cells = [label(f, f"{want[i]}: {stamp(film, i)}", 320) for i, f in zip(range(a, b), film.proxy(a, b)) if i in want]
    for k in range(0, len(cells), 48):
        grid(cells[k : k + 48], 6, out / f"shots_{n0 + k:04d}.jpg")


def cmd_frame(film, args):
    """One frame with a coordinate grid, for choosing boxes and points."""
    (f,) = film.proxy(args.number, args.number + 1)
    f = cv2.resize(f, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    for v in range(0, PROXY_W, 60):
        for vertical in (True, False):
            if not vertical and v * 2 >= f.shape[0]:
                continue
            p, q = ((v * 2, 0), (v * 2, f.shape[0])) if vertical else ((0, v * 2), (f.shape[1], v * 2))
            cv2.line(f, p, q, (90, 90, 90), 1)
            cv2.putText(f, str(v), (p[0] + 3, p[1] + 14), 0, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
    out = film.work / f"frame_{args.number}.png"
    cv2.imwrite(str(out), f)
    print(out)


def segments(film):
    """Parts to encode again: the edited frames, widened to the nearest points where the film can be cut."""
    (_, L), C, R = load_edits(film), cuts(film), []

    def wide(a, b):
        k = np.searchsorted(film.ends, b)
        return [int(film.starts[np.searchsorted(film.starts, a, "right") - 1]), int(film.ends[k]) if k < len(film.ends) else len(film.pts)]

    for e in L:
        if e.get("op") != "remove":
            fade = int(e.get("fade", 5 if e.get("op") == "card" else 0))
            R.append(wide(max(film.first, e["a"] - fade), min(film.last, e["b"] + fade)))
    for c in C:
        r = wide(c.a - c.n, c.b)
        if not kept(*r, C):  # a part needs at least one frame
            r = wide(c.a, c.b + 1) if c.b < len(film.pts) else wide(c.a - 1, c.b)
        R.append(r)
    out = []
    for a, b in sorted(R):
        if out and a <= out[-1][1]:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([a, b])
    return out


def cmd_plan(film, args):
    """What will change, plus a sheet of the frames around every edge."""
    _, L = load_edits(film)
    S, cells = segments(film), []
    for e in L:
        a, b = e["a"], e["b"]
        print(f"{e['name']:<24} {e.get('op', '?'):<8} frames {a}-{b}  {stamp(film, a)}  {(b - a) / film.fps:.1f} s")
        lo, hi = max(film.first, a - 2), min(film.last, b + 2)
        edge = [i for i in (a - 2, a - 1, a, b - 1, b, b + 1)]
        got = {i: f for i, f in zip(range(lo, hi), film.proxy(lo, hi)) if i in edge}
        for i in edge:
            c = label(got.get(i, np.zeros((film.meta["proxy_height"], PROXY_W, 3), np.uint8)), f"{e['name']} {i}", 320)
            if a <= i < b:
                cv2.rectangle(c, (0, 0), (c.shape[1] - 1, c.shape[0] - 1), (0, 0, 255), 4)
            cells.append(c)
    C = cuts(film)
    total = sum(len(kept(a, b, C)) for a, b in S)
    if C:
        gone = sum(c.b - c.a for c in C)
        print(f"removes {len(C)} scenes, {gone} frames, {gone / film.fps:.1f} s. Edits inside them are skipped")
    print(f"{len(L)} ranges, {sum(e['b'] - e['a'] for e in L)} frames | encode {len(S)} parts, {total} frames, {100 * total / len(film.pts):.1f}% of the film")
    out = film.work / "sheets"
    out.mkdir(exist_ok=True)
    for k in range(0, len(cells), 60):
        grid(cells[k : k + 60], 6, out / f"edges_{k // 60:02d}.jpg")


def to_bgr(film, buf):
    return cv2.cvtColor((np.asarray(buf).reshape(film.H * 3 // 2, film.W) >> 2).astype(np.uint8), cv2.COLOR_YUV2BGR_I420)


def cmd_review(film, args):
    """Every frame of one edit, film above and result below, plus large pairs of the first, middle, last and fastest frame."""
    make, L = load_edits(film, args.name)
    if L[0].get("op") == "remove":
        raise EditError("a removed scene has nothing to review. Use preview and listen to the join")
    out = film.dir / "review" / args.name
    shutil.rmtree(out, ignore_errors=True)  # an old sheet next to a new one was reviewed by mistake
    out.mkdir(parents=True)
    for e in L:
        a, b, (x0, y0, x1, y1) = e["a"], e["b"], film.active
        E = make(a, b)
        one = next(q for q in E if q.a == a and q.b == b)
        if one.mask:
            y, x = np.nonzero(np.maximum.reduce([one.raw_mask(i) for i in range(a, b)]))
            if len(x):
                s = film.W / one.mask["shape"][1]
                px, py = (np.ptp(x) + 1) * s * 0.15, (np.ptp(y) + 1) * s * 0.15
                x0, x1 = int(max(x0, x.min() * s - px)), int(min(x1, x.max() * s + px))
                y0, y1 = int(max(y0, y.min() * s - py)), int(min(y1, y.max() * s + py))
        cells, large, last, fastest = [], {}, None, (-1.0, None, None)
        for i, src, new in edited(film, E, a, b):
            pair = np.vstack([to_bgr(film, p)[y0:y1, x0:x1] for p in (src, new)])
            cells.append(label(pair, str(i), 240))
            tiny = cv2.resize(pair[: y1 - y0], (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
            speed = 0.0 if last is None else float(np.abs(tiny - last).mean())
            last = tiny
            if speed > fastest[0]:
                fastest = (speed, i, pair)
            if i in (a, (a + b) // 2, b - 1):
                large[i] = pair
        large[fastest[1]] = fastest[2]
        for i, pair in large.items():
            cv2.imwrite(str(out / f"frame_{i}.jpg"), pair, [1, 95])
        for k in range(0, len(cells), 24):
            grid(cells[k : k + 24], 8, out / f"all_{a + k}.jpg")
    print(out)


def cmd_preview(film, args):
    """A short clip of one edit with sound, original above and edited below."""
    change = {}
    for kv in args.set or []:
        k, _, v = kv.partition("=")
        try:
            change[k] = json.loads(v)
        except ValueError:
            change[k] = v
    if any(e["name"] == args.name and e.get("op") == "remove" for e in film.edits()):
        if change:
            raise EditError("--set does not work for a removed scene, change edit.toml")
        return preview_join(film, args)
    make, L = load_edits(film, args.name, change)
    out = film.dir / "samples"
    out.mkdir(exist_ok=True)
    pad = round((1.0 if args.pad is None else args.pad) * film.fps)
    a, b = max(film.first, L[0]["a"] - pad), min(film.last, L[0]["b"] + pad)
    path = out / f"{args.name}_{args.tag or L[0]['op']}.mp4"
    w = min(film.W, 1920) // 2 * 2
    x0, y0, x1, y1 = film.active
    crop = f"crop={x1 - x0}:{y1 - y0}:{x0}:{y0},scale={w}:-2"
    vf = f"[0:v]split[p][q];[p]crop=iw:ih/2:0:0,{crop}[a];[q]crop=iw:ih/2:0:ih/2,{crop}[b];[a][b]vstack[v]" if not args.single else f"[0:v]{crop}[v]"
    t = film.time(a) + 0.3 / film.fps
    e = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p10le", "-s", f"{film.W}x{film.H * (1 if args.single else 2)}",
        "-r", "/".join(map(str, film.meta["fps"])), *color_args(film), "-i", "-", "-ss", f"{t:.3f}", "-t", f"{(b - a) / film.fps:.3f}", "-i", str(film.path),
        "-filter_complex", vf, "-map", "[v]", "-map", "1:a:0?", "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", *color_args(film),
        "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
    stills, want = [], set(np.linspace(L[0]["a"], L[0]["b"] - 1, 6).astype(int).tolist())
    for i, src, new in edited(film, make(a, b), a, b):
        if args.single:
            e.stdin.write(new.tobytes())
        else:
            both = [np.vstack([p, q]) for p, q in zip(planes(src, film.W, film.H), planes(new, film.W, film.H))]
            e.stdin.write(b"".join(p.tobytes() for p in both))
        if i in want:
            stills.append(label(to_bgr(film, new)[y0:y1, x0:x1], str(i), 640))
    e.stdin.close()
    if e.wait():
        raise EditError("the preview could not be encoded")
    print(path)
    grid(stills, 3, path.with_suffix(".jpg"))


def preview_join(film, args):
    """The film across each removed scene of one edit, as it will play. Other edits are not shown."""
    out = film.dir / "samples"
    out.mkdir(exist_ok=True)
    x0, y0, x1, y1 = film.active
    sound = b"audio" in run("ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", film.path)
    for k, c in enumerate(c for c in cuts(film) if c.name == args.name):
        pad = round((4.0 if args.pad is None else args.pad) * film.fps)
        a, b = max(film.first, c.a - c.n - pad), min(film.last, c.b + pad)
        path = out / f"{c.name}_{args.tag or 'remove'}{k or ''}.mp4"
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p10le", "-s", f"{film.W}x{film.H}", "-r", "/".join(map(str, film.meta["fps"])), *color_args(film), "-i", "-"]
        graph = f"[0:v]crop={x1 - x0}:{y1 - y0}:{x0}:{y0},scale={min(film.W, 1920) // 2 * 2}:-2[v]"
        # sound from the first kept frame to the join, then from the join to the end
        first, zero = ms(film, a) / 1000, film.meta["start_time"]
        end = ms(film, b) / 1000 if b < len(film.pts) else ms(film, b - 1) / 1000 + 1 / film.fps
        S = [(t, d) for t, d in ((first, c.s0 - first), (c.s1, end - c.s1 if c.t1 != NEVER else 0)) if d > 0.01] if sound else []
        for t, d in S:
            cmd += ["-ss", f"{max(t - zero, 0):.3f}", "-t", f"{d:.3f}", "-i", str(film.path)]
        if S:
            graph += ";" + "".join(f"[{i + 1}:a:0]" for i in range(len(S))) + f"concat=n={len(S)}:v=0:a=1[s]"
        cmd += ["-filter_complex", graph, "-map", "[v]", *(["-map", "[s]", "-c:a", "aac", "-b:a", "192k", "-ac", "2"] if S else []),
            "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", *color_args(film), "-movflags", "+faststart", str(path)]
        e, stills = subprocess.Popen(cmd, stdin=subprocess.PIPE), []
        near = {*range(c.a - c.n - 2, c.a), *range(c.b, c.b + 2)}
        for i, _, new in edited(film, [], a, b, [c]):
            e.stdin.write(new.tobytes())
            if i in near:
                stills.append(label(to_bgr(film, new)[y0:y1, x0:x1], str(i), 480))
        e.stdin.close()
        if e.wait():
            raise EditError("the preview could not be encoded")
        print(path)
        grid(stills, 4, path.with_suffix(".jpg"))


# --- making --------------------------------------------------------------------
def color_args(film):
    """Color tags. Give them for input and output: with output tags only, ffmpeg converts the colors."""
    flag = {"color_range": "-color_range", "color_space": "-colorspace", "color_primaries": "-color_primaries", "color_transfer": "-color_trc", "chroma_location": "-chroma_sample_location"}
    return [x for k, f in flag.items() if film.meta["color"].get(k) not in (None, "unknown", "unspecified") for x in (f, film.meta["color"][k])]


def part_file(film, L, a, b):
    """The file name holds a hash of everything that affects this part, so only changed parts are encoded again."""
    use = [e for e in L if e["a"] - 60 < b and e["b"] + 60 > a]
    files = [Path(__file__).with_name("ops.py")] + [film.dir / "masks" / f"{e['mask']}.npz" for e in use if e.get("mask")]
    files += [p for e in use if e.get("op") == "replace" for p in sorted((gen_folder(film, {"name": e["picture"]} if isinstance(e.get("picture"), str) else e) / "out").glob("*.png"))]
    marks = [[p.name, p.stat().st_size, p.stat().st_mtime_ns] for p in files if p.exists()]
    key = json.dumps([use, marks, film.active, film.cfg.get("encode")], sort_keys=True, default=str)
    return film.work / "parts" / f"{a}-{b}_{hashlib.sha256(key.encode()).hexdigest()[:10]}.mkv"


def cmd_render(film, args):
    """Encodes the edited parts. Finished parts are skipped, so it can be stopped and started again."""
    (make, L), C = load_edits(film), cuts(film)
    (film.work / "parts").mkdir(exist_ok=True)
    enc = {"crf": 18, "preset": "medium", **film.cfg.get("encode", {})}
    level = film.meta["level"]
    for k, (a, b) in enumerate(segments(film)):
        out = part_file(film, L, a, b)
        if out.exists():
            print(f"part {k} {a}-{b} already done")
            continue
        tmp = out.with_suffix(".tmp.mkv")
        opts = "open-gop=0:keyint=48:min-keyint=1:repeat-headers=1:log-level=error"
        if film.codec == "hevc":
            opts += f":level-idc={round(level / 3)}" if level else ""
            codec = ["-c:v", "libx265", "-x265-params", opts + ":aq-mode=3"]
        else:
            codec = ["-c:v", "libx264", "-g", "48", "-flags", "+cgop"] + (["-level", f"{level / 10:.1f}"] if level else [])
        e = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p10le", "-s", f"{film.W}x{film.H}",
            "-r", "/".join(map(str, film.meta["fps"])), *color_args(film), "-i", "-", *codec, "-preset", enc["preset"], "-crf", str(enc["crf"]),
            "-pix_fmt", film.meta["pix_fmt"], *color_args(film), str(tmp)], stdin=subprocess.PIPE)
        for _, _, new in edited(film, make(a, b), a, b, C):
            e.stdin.write(new.tobytes())
        e.stdin.close()
        if e.wait():
            raise EditError(f"part {a}-{b} could not be encoded")
        os.replace(tmp, out)
        print(f"part {k} {a}-{b} done", flush=True)


def cmd_assemble(film, args):
    """Joins the parts with the untouched packets, then adds all sound, subtitles and chapters from the film."""
    _, L = load_edits(film)
    S = [(a, b, part_file(film, L, a, b)) for a, b in segments(film)]
    missing = [p.name for _, _, p in S if not p.exists()]
    if missing:
        raise EditError(f"{len(missing)} parts are not encoded yet, run render first")
    out = Path(args.output).resolve()
    if out.exists() or out == film.path.resolve():
        raise EditError(f"{out.name} already exists, choose another name")
    video = out.with_name(out.stem + ".video.tmp.mkv")
    C = cuts(film)
    decode_times = splice(film, S, video, C)
    more, opts = mux_args(film, C)
    # the film is the first input so ffmpeg copies every tag by itself. -copyts keeps sound and picture aligned
    run("ffmpeg", "-v", "error", "-n", "-copyts", "-i", film.path, "-copyts", "-i", video, *more, "-map", "1:v:0", "-map", "0", "-map", "-0:v:0", "-c", "copy", "-bsf:v:0", decode_times, *opts,
        "-disposition:v:0", "default", "-max_interleave_delta", "0", "-avoid_negative_ts", "disabled", out)
    video.unlink()
    print(out)


def cmd_verify(film, args):
    """Compares the finished file with the film. Exit code 1 if anything is wrong."""
    out, bad, C = Path(args.output), [], cuts(film)

    def check(name, ok, note=""):
        print("PASS" if ok else "FAIL", name, note)
        if not ok:
            bad.append(name)

    def info(p):
        j = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-of", "json", p))
        skip = ("BPS", "DURATION", "NUMBER_OF", "_STATISTICS", "ENCODER", "HANDLER_NAME", "VENDOR_ID")
        tags = lambda t: {k.lower(): v for k, v in t.items() if not k.upper().startswith(skip)}
        # the picture goes first in the finished file, whatever its place in the film
        st = sorted(j["streams"], key=lambda s: s["codec_type"] != "video")
        return ([(s["codec_type"], s.get("codec_name"), s.get("channels"), s.get("width"), s.get("height")) for s in st],
            [(tags(s.get("tags", {})), s["disposition"]["default"], s["disposition"]["forced"]) for s in st if s["codec_type"] != "video"])

    x, y = info(film.path), info(out)
    check("streams", x[0] == y[0], f"{len(y[0])} streams")
    check("names, languages and defaults", x[1] == y[1])
    p, q = chapters(film.path, C), chapters(out, [])
    check("chapters", len(p) == len(q) and all(abs(u[0] - v[0]) < 0.01 and u[2].get("title") == v[2].get("title") for u, v in zip(p, q)), f"{len(q)} chapters")
    hashes = lambda p, *drop: [l.split(",", 1)[1] for l in run("ffmpeg", "-v", "error", "-copyts", "-i", p, "-map", "0", "-map", "-0:v", "-map", "-0:t?", "-c", "copy", *drop, "-f", "streamhash", "-hash", "md5", "-").decode().split()]
    if any(s[0] not in ("video", "attachment") for s in x[0]):
        check("sound and subtitles are identical", hashes(film.path, *drop_args(film, C)) == hashes(out), "apart from the removed scenes" if C else "")
    if C:
        wrong = check_joins(film, out, C)
        check("sound fits the picture after each join", not wrong, "; ".join(wrong[:5]))
    t = sorted(float(v.strip(",")) for v in run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0", out).decode().split())
    want = np.array([new_ms(ms(film, i), C) / 1000 for i in kept(0, len(film.pts), C)])
    off = np.abs(np.array(t) - want) * 1000 if len(t) == len(want) else np.array([1e6])
    check("frame count and times", off.max() < 1.5, f"{len(t)} of {len(want)} frames, largest error {off.max():.1f} ms at frame {off.argmax()}")
    if bad:
        return bad
    # the expected frame is made again from the film, so a wrong, shifted or missing edit shows up as a difference
    make, _ = load_edits(film)
    S, new_part, plain, worst = segments(film), np.zeros(len(film.pts), bool), [0.0], [0.0]
    for a, b in S:
        new_part[a:b] = True
    for k, (a, b) in enumerate(S):
        # stay out of the next part, because its removed scene must not be read halfway
        lo, hi = max(S[k - 1][1] if k else 0, a - 12), min(S[k + 1][0] if k + 1 < len(S) else len(film.pts), b + 12)
        at = film.time(lo) - (ms(film, lo) - new_ms(ms(film, lo), C)) / 1000
        log = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{max(at, 0):.6f}", "-i", str(out), "-map", "0:v:0", "-frames:v", str(len(kept(lo, hi, C))), "-fps_mode", "passthrough",
            "-pix_fmt", "yuv420p10le", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for i, src, new in edited(film, make(a, b), lo, hi, C):
            r = log.stdout.read(film.W * film.H * 3)
            if len(r) != film.W * film.H * 3:
                check(f"decoding of part {a}-{b}", False, f"stopped at frame {i}")
                break
            d = np.abs(np.frombuffer(r, np.uint16).astype(np.int32) - new.astype(np.int32))
            if not new_part[i]:
                plain.append(float(d.max()))
            elif a <= i < b:
                worst.append(float(d.mean()))
        log.stdout.close()
        text = log.stderr.read().decode(errors="replace").strip()
        log.wait()
        if text:
            check(f"decoding of part {a}-{b}", False, text[:300])
    check("frames next to each part are bit-identical", max(plain) == 0, f"largest difference {max(plain):.0f}")
    check("edited parts match the plan", max(worst) < args.limit, f"worst mean difference {max(worst):.2f} of 1023")
    return bad


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("-p", "--project", default=".")
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("init", help="make a project folder for a film")
    c.add_argument("film")
    s.add_parser("index", help="read the film, find frames, shots and splice points")
    c = s.add_parser("sheet", help="contact sheets of shots or frames")
    c.add_argument("--shots", type=int, nargs=2)
    c.add_argument("--frames", type=int, nargs=2)
    c.add_argument("--count", type=int, default=24)
    c = s.add_parser("frame", help="one frame with coordinates")
    c.add_argument("number", type=int)
    s.add_parser("plan", help="list the edits and show the frames around each edge")
    c = s.add_parser("preview", help="sample clip of one edit")
    c.add_argument("name")
    c.add_argument("--set", action="append", help="try another setting, for example --set op=fill")
    c.add_argument("--tag")
    c.add_argument("--pad", type=float, help="seconds before and after, default 1, or 4 for a removed scene")
    c.add_argument("--single", action="store_true", help="edited picture only")
    c = s.add_parser("review", help="every frame of one edit next to the film, for checking")
    c.add_argument("name")
    s.add_parser("render", help="encode the edited parts")
    c = s.add_parser("assemble", help="write the finished film")
    c.add_argument("output")
    c = s.add_parser("verify", help="check the finished film")
    c.add_argument("output")
    c.add_argument("--limit", type=float, default=6)
    c = s.add_parser("gen", help="generate new picture content for a replace edit")
    c.add_argument("names", nargs="*", help="replace edits, default all")
    c.add_argument("--looks", nargs="*", help="compare these looks on one frame per edit")
    c.add_argument("--workers", help="server list, default ~/.agents/config/tol/render-farm.toml")
    args = p.parse_args()
    if args.cmd == "init":
        return cmd_init(args)
    film = Film(args.project)
    if args.cmd != "index" and not film.ready:
        raise EditError("run index first")
    if args.cmd == "gen":
        from generate import cmd_gen

        return cmd_gen(film, args)
    return globals()["cmd_" + args.cmd](film, args)


if __name__ == "__main__":
    try:
        sys.exit(1 if main() else 0)
    except EditError as e:
        sys.exit(f"error: {e}")
