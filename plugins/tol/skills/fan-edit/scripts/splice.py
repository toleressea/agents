"""Replaces parts of a video stream with new parts and copies all other pictures without encoding them again."""
import heapq
from fractions import Fraction

import av

from film import EditError, nal_type, nal_types
from remove import kept, ms, new_ms

SPS = {"h264": 7, "hevc": 33}
AUD = {"h264": 9, "hevc": 35}  # access unit delimiter, must stay first in a packet


def param_sets(extradata, codec):
    """Decoder settings (SPS, PPS, VPS) stored in the file header, as raw units."""
    x, out = bytes(extradata), []

    def take(i, count):
        for _ in range(count):
            n = int.from_bytes(x[i : i + 2], "big")
            out.append(x[i + 2 : i + 2 + n])
            i += 2 + n
        return i

    if codec == "hevc":
        size, i = (x[21] & 3) + 1, 23
        for _ in range(x[22]):
            i = take(i + 3, int.from_bytes(x[i + 1 : i + 3], "big"))
    else:
        size = (x[4] & 3) + 1
        i = take(6, x[5] & 31)
        take(i + 1, x[i])
    if size != 4:
        raise EditError("this film uses an unusual packet layout. Remux it with mkvmerge or ffmpeg first")
    return out


def with_sets(data, sets, codec):
    """Puts decoder settings at the start of a keyframe, after its delimiter if it has one.

    Every keyframe needs them. The parts use other settings than the film, and after a jump a player
    would otherwise decode with the settings of the place it came from.
    """
    if SPS[codec] in nal_types(codec, data):
        return data
    n = int.from_bytes(data[:4], "big") + 4 if nal_type(codec, data[4]) == AUD[codec] else 0
    return data[:n] + b"".join(len(s).to_bytes(4, "big") + s for s in sets) + data[n:]


def as_join(data):
    """Marks an HEVC open keyframe (CRA, 21) as a join (BLA without leading pictures, 18), so decoders restart their frame order."""
    x, i = bytearray(data), 0
    while i + 4 < len(x):
        if nal_type("hevc", x[i + 4]) == 21:
            x[i + 4] = x[i + 4] & 0x81 | 18 << 1
        i += 4 + int.from_bytes(x[i : i + 4], "big")
    return bytes(x)


def splice(film, segments, out_path, C=()):
    """segments: [(a, b, file)] in order, where a is in film.starts and b in film.ends or the end of the film.

    Each scene of the cuts C lies inside one segment, whose file does not contain its frames.
    Returns the ffmpeg filter that gives the packets their decoding times back, because Matroska does not store them.
    """
    codec, tb = film.codec, film.meta["time_base"]
    src = av.open(str(film.path))
    v = src.streams.video[0]
    trigger = dict(zip(film.starts.tolist(), film.start_keys.tolist()))
    home = param_sets(v.codec_context.extradata, codec)

    def segment(a, b, path):
        c = av.open(str(path))
        s = c.streams.video[0]
        sets, n, keep = param_sets(s.codec_context.extradata, codec), 0, kept(a, b, C)
        for p in c.demux(s):
            if p.size:
                i = round(float(p.pts * s.time_base) * film.fps)
                if not 0 <= i < len(keep):
                    raise EditError(f"{path.name}: unexpected frame time")
                yield new_ms(ms(film, keep[i]), C), p.is_keyframe, with_sets(bytes(p), sets, codec) if p.is_keyframe else bytes(p)
                n += 1
        c.close()
        if n != len(keep):
            raise EditError(f"{path.name} has {n} frames, expected {len(keep)}")

    def parts():
        todo, skip_to, resumed, joined = list(segments), None, None, False
        for p in src.demux(v):
            if not p.size:
                continue
            if skip_to is not None:
                if p.pts != skip_to:
                    continue
                skip_to, resumed, joined = None, p.pts, True
            if resumed is not None and p.pts < resumed:
                continue  # stored after the keyframe but shown before it, so the part already has it
            if todo and p.pts == trigger[todo[0][0]]:
                a, b, path = todo.pop(0)
                yield from segment(a, b, path)
                skip_to = film.pts[b] if b < len(film.pts) else float("inf")
                continue
            data = as_join(bytes(p)) if joined and codec == "hevc" else bytes(p)
            yield new_ms(round(p.pts * tb[0] * 1000 / tb[1]), C), p.is_keyframe, with_sets(data, home, codec) if p.is_keyframe else data
            joined = False
        if todo:
            raise EditError(f"no splice point found for frame {todo[0][0]}")

    out = av.open(str(out_path), "w", format="matroska")
    o = out.add_stream_from_template(v)
    o.metadata.update(v.metadata)
    count, last, late, step, zero = 0, -(10**9), 0, 1000 / film.fps, ms(film, 0)
    look, delay, times, held = 40, 1000, [], []

    def put(item):
        nonlocal count, last, late
        t, key, data = item
        late = max(late, count * step - (t - zero))
        dts = max(last + 1, min(t, heapq.heappop(times) - delay))
        if dts > t:
            raise EditError("frame order is too deep for this tool")
        x = av.Packet(data)
        x.pts, x.dts, x.duration, x.is_keyframe, x.stream = t, dts, round(1000 / film.fps), key, o
        x.time_base = Fraction(1, 1000)
        out.mux(x)
        last, count = dts, count + 1

    for item in parts():
        held.append(item)
        heapq.heappush(times, item[0])
        if len(held) > look:
            put(held.pop(0))
    while held:
        put(held.pop(0))
    out.close()
    src.close()
    want = len(film.pts) - sum(c.b - c.a for c in C)
    if count != want:
        raise EditError(f"spliced {count} frames, expected {want}")
    # left alone, ffmpeg guesses these times and then moves frames that were stored in a deeper order than it expected
    return f"setts=pts=PTS:dts='round({zero - late - 2:.3f}+N*{step:.9f})'"
