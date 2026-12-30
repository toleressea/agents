"""Takes scenes out of the film: which frames and times go, and how sound, subtitles and chapters follow.

Sound and subtitles are never encoded again. Whole packets are dropped and the later ones move forward.
"""
import json
from collections import namedtuple

from film import EditError, run

TRANSITIONS = ("cut", "dissolve", "wipe-up", "wipe-down", "wipe-left", "wipe-right")
# frames a..b-1 go. The n frames before a show the transition into the n frames before b. t0 and t1 are the seconds of
# frames a and b. Sound changes from s0 to s1, in the middle of the transition, and s1 - s0 == t1 - t0
Cut = namedtuple("Cut", "name a b n kind t0 t1 s0 s1")
NEVER = 1e9  # the end time of a cut that runs to the end of the film
# these subtitles have no duration: each packet shows a picture or clears it
STATE = ("hdmv_pgs_subtitle", "dvb_subtitle")
# TrueHD can only start decoding at a major sync. Starting elsewhere can give loud noise
SYNC = {"truehd": b"\xf8\x72\x6f\xba", "mlp": b"\xf8\x72\x6f\xbb"}


def ms(film, i):
    num, den = film.meta["time_base"]
    return round(int(film.pts[i]) * num * 1000 / den)


def cuts(film):
    """All remove edits, in film order."""
    out = []
    for e in film.edits():
        if e.get("op") != "remove":
            continue
        kind = e.get("transition", "cut")
        if kind not in TRANSITIONS:
            raise EditError(f"{e['name']}: transition must be one of {', '.join(TRANSITIONS)}")
        n = 0 if kind == "cut" else int(e.get("transition_frames", 24))
        a, b = e["a"], e["b"] + n
        if n and (n < 2 or a - n < film.first or b > film.last):
            raise EditError(f"{e['name']}: the transition needs {max(n, 2)} frames on both sides of the removed scene")
        t0, t1 = ms(film, a) / 1000, ms(film, b) / 1000 if b < len(film.pts) else NEVER
        lead = round(n / 2 / film.fps, 3)
        out.append(Cut(e["name"], a, b, n, kind, t0, t1, t0 - lead, t1 - lead))
    out.sort(key=lambda c: c.a)
    for p, q in zip(out, out[1:]):
        if q.a - q.n <= p.b:
            raise EditError(f"{p.name} and {q.name} overlap or touch. Make them one edit")
    if sum(c.b - c.a for c in out) >= len(film.pts):
        raise EditError("the edits remove the whole film")
    return out


def kept(a, b, C):
    """Frame numbers in a..b-1 that stay."""
    return [i for i in range(a, b) if not any(c.a <= i < c.b for c in C)]


def new_ms(t, C):
    """Time of a kept frame in the finished film, in milliseconds."""
    return t - sum(round((c.t1 - c.t0) * 1000) for c in C if t >= round(c.t1 * 1000))


def new_time(t, C):
    """Any time in seconds after the cuts. Times inside a removed scene fall on the join."""
    return t - sum(min(max(t - c.s0, 0), c.s1 - c.s0) for c in C)


def probe(path, *what):
    return json.loads(run("ffprobe", "-v", "error", *what, "-of", "json", path))


def chapters(path, C):
    """(start, end, tags) of every chapter that is left."""
    L = [(new_time(float(c["start_time"]), C), new_time(float(c["end_time"]), C), c.get("tags", {})) for c in probe(path, "-show_chapters")["chapters"]]
    return [c for c in L if not C or c[1] - c[0] >= 1]


def points(film, streams, C):
    """Per stream and cut: the last picture subtitle packet inside the scene, and the first place where TrueHD can start again."""
    import av

    want = {s["index"]: s["codec_name"] for s in streams if s["codec_name"] in STATE or s["codec_name"] in SYNC}
    out = {}
    if not want:
        return out
    with av.open(str(film.path)) as f:
        v = f.streams.video[0]
        for k, c in enumerate(C):
            f.seek(max(0, int(c.s0 * 1_000_000)))
            for p in f.demux([v] + [f.streams[i] for i in want]):
                if p.pts is None:
                    continue
                t, i = float(p.pts * p.time_base), p.stream.index
                if i == v.index:
                    if t > c.s1 + 2:
                        break
                elif want[i] in STATE:
                    if c.s0 <= t < c.s1:
                        out[i, k] = p.pts
                elif t >= c.s1 and (i, k) not in out and bytes(p)[4:8] == SYNC[want[i]]:
                    out[i, k] = t
    return out


def filters(film, C):
    """Per sound and subtitle stream: (ffmpeg stream name, expression for dropped packets, filter that moves the others)."""
    streams = [s for s in probe(film.path, "-show_streams")["streams"] if s["codec_type"] in ("audio", "subtitle")]
    at, count, out = points(film, streams, C), {"audio": 0, "subtitle": 0}, []
    num = lambda v: f"{v:.4f}"
    moved = lambda t: f"({t}" + "".join(f"-clip({t}-{num(c.s0)},0,{num(c.s1 - c.s0)})" for c in C) + ")"
    for s in streams:
        kind, codec, i = s["codec_type"], s["codec_name"], s["index"]
        name = f"{kind[0]}:{count[kind]}"
        count[kind] += 1
        if kind == "audio":
            # a packet belongs to the side where its middle is, so picture and sound differ by half a packet at most
            mid = "(pts+d/2)*tb"
            drop = [f"gte({mid},{num(c.s0)})*lt({mid},{num(at.get((i, k), c.s1))})" for k, c in enumerate(C)]
            back = "".join(f"-gte((PTS+DURATION/2)*TB,{num(c.s1)})*{num(c.s1 - c.s0)}/TB" for c in C)
            move = f"setts=ts='round(PTS{back})'"
        elif codec in STATE:
            # the last packet inside the scene moves to the join, because it decides what is on screen after it
            drop = [f"gte(pts*tb,{num(c.s0)})*lt(pts*tb,{num(c.s1)})*not(eq(pts,{at.get((i, k), -1)}))" for k, c in enumerate(C)]
            move = f"setts=ts='round({moved('PTS*TB')}/TB)'"
        else:
            drop = [f"gte(pts*tb,{num(c.s0)})*lte((pts+d)*tb,{num(c.s1)})" for c in C]
            start, end = moved("PTS*TB"), moved("(PTS+DURATION)*TB")
            move = f"setts=ts='round({start}/TB)':duration='round(({end}-{start})/TB)'"
        out.append((name, "+".join(drop), move))
    return out


def per_stream(values):
    """ffmpeg options from {stream: filter}. The most common filter of each kind is given once, because Windows limits the
    length of a command and films can have dozens of tracks. A later, more exact option wins."""
    out = []
    for kind in "as":
        L = {k: v for k, v in values.items() if k[0] == kind}
        if L:
            common = max(L.values(), key=list(L.values()).count)
            out += [f"-bsf:{kind}", common] + [x for k, v in L.items() if v != common for x in (f"-bsf:{k}", v)]
    return out


def mux_args(film, C):
    """Extra ffmpeg inputs and output options for the finished film. The chapter file is input 2."""
    if not C:
        return [], []
    esc = lambda v: "".join("\\" + ch if ch in "=;#\\\n" else ch for ch in str(v))
    text = [";FFMETADATA1"]
    for a, b, tags in chapters(film.path, C):
        text += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={round(a * 1000)}", f"END={round(b * 1000)}"] + [f"{esc(k)}={esc(v)}" for k, v in tags.items()]
    f = film.work / "chapters.txt"
    f.write_text("\n".join(text) + "\n", encoding="utf-8")
    opts = ["-map_chapters", "2"] + per_stream({name: f"noise=drop='{drop}',{move}" for name, drop, move in filters(film, C)})
    return ["-f", "ffmetadata", "-i", f], opts


def drop_args(film, C):
    """Only drops packets, to compare the film's sound with the finished file."""
    return per_stream({name: f"noise=drop='{drop}'" for name, drop, _ in filters(film, C)}) if C else []


def check_joins(film, path, C):
    """Compares the sound after each join with the film, packet by packet. Returns a list of problems."""
    import av

    def read(p, lo, hi):
        got = {}
        with av.open(str(p)) as f:
            sound = list(f.streams.audio)
            order = {s.index: k for k, s in enumerate(sound)}
            f.seek(max(0, int((lo - 1) * 1_000_000)))
            for q in f.demux([f.streams.video[0]] + sound):
                if q.pts is None:
                    continue
                t = float(q.pts * q.time_base)
                if q.stream.index in order:
                    if lo <= t < hi:
                        got.setdefault(order[q.stream.index], []).append((t, bytes(q)))
                elif t > hi + 2:
                    break
        return got

    bad = []
    for k, c in enumerate(C):
        if c.t1 == NEVER:
            continue
        after = min([1.5] + [n.s0 - c.s1 - 0.1 for n in C[k + 1 : k + 2]])  # stop before the next join
        join, off = new_time(c.s0, C), c.s1 - new_time(c.s1, C)
        new, old = read(path, join - 0.5, join + after), read(film.path, c.s1 - 0.1, c.s1 + after + 0.1)
        for track, P in new.items():
            times = [t for t, _ in P]
            gap = max((q - p for p, q in zip(times, times[1:])), default=0)
            if gap > 0.25:
                bad.append(f"{c.name}: sound track {track} has a hole of {gap:.2f} s")
            for t, data in P:
                if t > join + 0.3 and not any(abs(u - off - t) < 0.003 and data == other for u, other in old.get(track, [])):
                    bad.append(f"{c.name}: sound track {track} is wrong or shifted at {t:.3f} s")
                    break
    return bad
